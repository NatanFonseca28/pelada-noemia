"""Catálogo de clubes (football-data.org simulado, sem rede) e sorteio com nomes de clubes."""
import json
from io import BytesIO

import pytest
from PIL import Image

from app.core.config import get_settings
from app.services.team_catalog_service import TeamCatalogService
from tests.api.test_rounds import confirm_all, make_players, new_round

pytestmark = pytest.mark.asyncio(loop_scope="session")


def png() -> bytes:
    out = BytesIO()
    Image.new("RGB", (300, 300), "red").save(out, format="PNG")
    return out.getvalue()


SAFE_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
EVIL_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><script>alert(1)</script></svg>'


def payload(teams, start="2026-01-28"):
    return json.dumps({"season": {"startDate": start}, "teams": teams}).encode()


def team(api_id, short, tla, colors, crest):
    return {"id": api_id, "shortName": short, "tla": tla, "clubColors": colors, "crest": crest}


class FakeApi:
    def __init__(self, data):
        self.data = data
        self.crest_calls = 0

    async def __call__(self, url, headers):
        if url.startswith("https://crests.football-data.org/"):
            self.crest_calls += 1
            return SAFE_SVG if url.endswith("ok.svg") else EVIL_SVG if url.endswith(".svg") else png()
        code = url.split("/competitions/")[1].split("/")[0]
        return self.data[code]


async def test_sincroniza_clubes_escudos_e_sorteia(client, admin_headers, superadmin_headers, session_factory, monkeypatch):
    monkeypatch.setattr(get_settings(), "football_data_token", "teste")
    crest = "https://crests.football-data.org/"
    api = FakeApi({
        "BSA": payload([team(1, "Flamengo", "FLA", "Red / Black", crest + "1783.png"),
                        team(2, "Mineiro", "CAM", "Black / White", crest + "1766.png"),
                        team(3, "Coritiba", "COR", "Green / White", crest + "1.png"),
                        team(4, "Corinthians", "COR", "White / Black", crest + "2.png")]),
        "WC": payload([team(10, "Brazil", "BRA", "Yellow / Green", crest + "ok.svg"),
                       team(11, "Germany", "GER", "White / Black", crest + "evil.svg")], start="2026-06-11"),
    })
    async with session_factory() as s:
        done = await TeamCatalogService(s, fetch=api, pause=0).sync(["BSA", "WC"])
    assert done == {"BSA": 4, "WC": 2}
    assert api.crest_calls == 6

    comps = {c["code"]: c for c in (await client.get("/api/catalog/competitions", headers=admin_headers)).json()}
    assert comps["BSA"]["clubs"] == 4 and comps["BSA"]["season"] == 2026 and comps["WC"]["name"] == "Copa do Mundo"

    # 2ª sincronização: Coritiba saiu (rebaixado) e os escudos não são baixados de novo
    api.data["BSA"] = payload([team(1, "Flamengo", "FLA", "Red / Black", crest + "1783.png"),
                               team(2, "Mineiro", "CAM", "Black / White", crest + "1766.png"),
                               team(4, "Corinthians", "COR", "White / Black", crest + "2.png")])
    async with session_factory() as s:
        await TeamCatalogService(s, fetch=api, pause=0).sync(["BSA"])
    assert api.crest_calls == 6
    comps = {c["code"]: c for c in (await client.get("/api/catalog/competitions", headers=admin_headers)).json()}
    assert comps["BSA"]["clubs"] == 3

    # SVG seguro é servido com sandbox; o malicioso é recusado (fica o escudo gerado)
    from sqlalchemy import select

    from app.models.catalog import CatalogClub
    async with session_factory() as s:
        clubs = {c.name: c for c in await s.scalars(select(CatalogClub))}
    assert clubs["Brasil"].crest_path.endswith(".svg") and clubs["Alemanha"].crest_path is None
    assert clubs["Atlético-MG"].crest_path.endswith(".webp") and clubs["Corinthians"].tla == "COR"
    r = await client.get(f"/api/media/{clubs['Brasil'].crest_path}")
    assert r.status_code == 200 and "sandbox" in r.headers["content-security-policy"]

    # sorteio com o Brasileirão: nomes, siglas e escudos de clubes
    ids = await make_players(client, admin_headers, 15)
    rid = await new_round(client, admin_headers, "2026-11-25")
    await confirm_all(client, admin_headers, rid, ids)
    d = (await client.post(f"/api/rounds/{rid}/draw", json={"competition": "BSA"}, headers=admin_headers)).json()
    assert {t["name"] for t in d["teams"]} <= {"Flamengo", "Atlético-MG", "Corinthians"}
    assert all(t["abbr"] and t["crest_url"].startswith("/api/media/crests/") for t in d["teams"])
    assert d["draw"]["competition"] == "BSA"
    # sem campeonato: cores, como antes
    d = (await client.post(f"/api/rounds/{rid}/draw", json={}, headers=admin_headers)).json()
    assert [t["name"] for t in d["teams"]] == ["Verde", "Azul", "Vermelho"] and d["teams"][0]["crest_url"] is None
    # campeonato com menos clubes que times
    r = await client.post(f"/api/rounds/{rid}/draw", json={"competition": "WC"}, headers=admin_headers)
    assert r.status_code == 422 and "só 2 clubes" in r.json()["detail"]


async def test_sincronizar_so_superadmin_e_exige_token(client, admin_headers, superadmin_headers, monkeypatch):
    assert (await client.post("/api/catalog/sync", headers=admin_headers)).status_code == 403
    monkeypatch.setattr(get_settings(), "football_data_token", None)
    r = await client.post("/api/catalog/sync", headers=superadmin_headers)
    assert r.status_code == 422 and "FOOTBALL_DATA_TOKEN" in r.json()["detail"]


async def test_escolher_clube_de_cada_time_na_mao(client, admin_headers, session_factory, monkeypatch):
    from app.models.catalog import CatalogClub, CatalogCompetition
    async with session_factory() as s:
        for code, name in (("TST", "Teste"), ("TS2", "Teste 2")):
            if await s.get(CatalogCompetition, code) is None:
                s.add(CatalogCompetition(code=code, name=name, sort_order=99))
        await s.flush()
        for code, api_id, club, tla in (("TST", 901, "Fluminense", "FLU"), ("TST", 902, "Vasco", "VAS"),
                                        ("TST", 903, "Botafogo", "BOT"), ("TS2", 904, "Bahia", "BAH")):
            s.add(CatalogClub(competition_code=code, api_id=api_id, name=club, tla=tla, color="#7a0026"))
        await s.commit()

    clubs = (await client.get("/api/catalog/clubs?competition=TST", headers=admin_headers)).json()
    assert [c["name"] for c in clubs] == ["Botafogo", "Fluminense", "Vasco"]
    by_name = {c["name"]: c["id"] for c in (await client.get("/api/catalog/clubs", headers=admin_headers)).json()}

    ids = await make_players(client, admin_headers, 15)
    rid = await new_round(client, admin_headers, "2026-12-02")
    await confirm_all(client, admin_headers, rid, ids)
    d = (await client.post(f"/api/rounds/{rid}/draw", json={"competition": "TST"}, headers=admin_headers)).json()
    first, second = d["teams"][0], d["teams"][1]
    players_before = [[p["player_id"] for p in t["players"]] for t in d["teams"]]

    # clube de outro campeonato
    r = await client.put(f"/api/rounds/{rid}/teams/{first['id']}/club", json={"club_id": by_name["Bahia"]},
                         headers=admin_headers)
    assert r.status_code == 200, r.text
    teams = {t["id"]: t for t in r.json()["teams"]}
    assert teams[first["id"]]["name"] == "Bahia" and teams[first["id"]]["abbr"] == "BAH"

    # clube que já é de outro time: os dois trocam
    r = await client.put(f"/api/rounds/{rid}/teams/{first['id']}/club", json={"club_id": by_name[second["name"]]},
                         headers=admin_headers)
    teams = {t["id"]: t for t in r.json()["teams"]}
    assert teams[first["id"]]["name"] == second["name"] and teams[second["id"]]["name"] == "Bahia"
    # os jogadores não mudam
    assert [[p["player_id"] for p in t["players"]] for t in r.json()["teams"]] == players_before

    # time de outra rodada / clube inexistente
    assert (await client.put(f"/api/rounds/{rid}/teams/999999/club", json={"club_id": by_name["Bahia"]},
                             headers=admin_headers)).status_code == 404
    assert (await client.put(f"/api/rounds/{rid}/teams/{first['id']}/club", json={"club_id": 999999},
                             headers=admin_headers)).status_code == 404

    # times travados: não troca
    await client.post(f"/api/rounds/{rid}/lock", headers=admin_headers)
    r = await client.put(f"/api/rounds/{rid}/teams/{first['id']}/club", json={"club_id": by_name["Vasco"]},
                         headers=admin_headers)
    assert r.status_code == 422 and "travados" in r.json()["detail"]


async def test_cenarios_do_sorteio_so_superadmin(client, admin_headers, superadmin_headers):
    assert (await client.get("/api/draw/scenarios", headers=admin_headers)).status_code == 403
    r = await client.get("/api/draw/scenarios?goalkeepers=2", headers=superadmin_headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["per_team"] == 5 and data["goalkeepers"] == 2
    two = next(s for s in data["scenarios"] if s["teams"] == 2 and not s["short"])
    assert two["line_min"] == 10 and two["line_max"] == 10


async def test_serie_b_e_c_ja_vem_cadastradas_e_sorteiam(client, admin_headers):
    comps = (await client.get("/api/catalog/competitions", headers=admin_headers)).json()
    by_code = {c["code"]: c for c in comps}
    assert by_code["BSB"]["clubs"] == 20 and by_code["BSC"]["clubs"] == 20 and by_code["BSB"]["season"] == 2026
    codes = [c["code"] for c in comps]
    assert codes.index("BSB") < codes.index("BSC") < codes.index("CL") if "CL" in codes else True

    for code in ("BSB", "BSC"):
        clubs = (await client.get(f"/api/catalog/clubs?competition={code}", headers=admin_headers)).json()
        assert len({c["name"] for c in clubs}) == 20 and len({c["tla"] for c in clubs}) == 20
        assert all(c["crest"] is None for c in clubs)  # escudo gerado pelo app

    ids = await make_players(client, admin_headers, 15)
    rid = await new_round(client, admin_headers, "2026-12-16")
    await confirm_all(client, admin_headers, rid, ids)
    d = (await client.post(f"/api/rounds/{rid}/draw", json={"competition": "BSC"}, headers=admin_headers)).json()
    assert len(d["teams"]) == 3 and all(t["abbr"] for t in d["teams"])


async def test_estaduais_2026_entre_o_brasileirao_e_os_internacionais(client, admin_headers):
    comps = (await client.get("/api/catalog/competitions", headers=admin_headers)).json()
    codes = [c["code"] for c in comps]
    by_code = {c["code"]: c for c in comps}
    assert by_code["SP1"]["name"] == "Paulistão A1" and by_code["SP1"]["clubs"] == 16
    assert by_code["RJ2"]["clubs"] == 12 and by_code["SP1"]["season"] == 2026
    assert codes.index("BSC") < codes.index("AC1") < codes.index("TO1")
    clubs = (await client.get("/api/catalog/clubs?competition=RS1", headers=admin_headers)).json()
    assert {"Grêmio", "Internacional"} <= {c["name"] for c in clubs}


async def test_escudos_do_commons_e_reaproveitamento_da_serie_a(client, admin_headers, superadmin_headers,
                                                                  session_factory):
    from sqlalchemy import select

    from app.models.catalog import CatalogClub
    from app.models.media import MediaFile

    calls = []

    async def fake(url, headers):
        calls.append(url)
        assert url.startswith("https://commons.wikimedia.org/wiki/Special:FilePath/")
        return png()

    async with session_factory() as s:
        # Cruzeiro "oficial" (football-data.org) já com escudo: o do Mineiro reaproveita
        s.add(MediaFile(path="crests/cruz-oficial.webp", content_type="image/webp", content=b"x"))
        if await s.scalar(select(CatalogClub).where(CatalogClub.competition_code == "BSA",
                                                    CatalogClub.name == "Cruzeiro")) is None:
            from app.models.catalog import CatalogCompetition
            if await s.get(CatalogCompetition, "BSA") is None:
                s.add(CatalogCompetition(code="BSA", name="Brasileirão Série A"))
                await s.flush()
            s.add(CatalogClub(competition_code="BSA", api_id=777, name="Cruzeiro", tla="CRU", color="#1d4ed8",
                              crest_path="crests/cruz-oficial.webp"))
        await s.commit()
        done = await TeamCatalogService(s, fetch=fake, pause=0).sync_commons_crests()
    assert done > 100 and calls  # um download por arquivo, mesmo com o clube em 2 campeonatos
    assert len(calls) == len(set(calls))

    clubs = {(c["competition_code"], c["name"]): c for c in
             (await client.get("/api/catalog/clubs", headers=admin_headers)).json()}
    assert clubs[("BSB", "Avaí")]["crest"].startswith("/api/media/crests/commons-")
    assert clubs[("BSB", "Avaí")]["crest"] == clubs[("SC1", "Avaí")]["crest"]
    assert clubs[("BSB", "Ceará")]["crest"] == clubs[("CE1", "Ceará")]["crest"] is not None  # mesmo clube, mesmo escudo
    cruz = clubs[("MG1", "Cruzeiro")]["crest"]
    assert cruz == "/api/media/crests/cruz-oficial.webp" or cruz.startswith("/api/media/crests/")
    assert clubs[("BSC", "Floresta")]["crest"] is None  # sem escudo livre confirmado: escudo gerado

    # rodar de novo não baixa nada
    calls.clear()
    async with session_factory() as s:
        await TeamCatalogService(s, fetch=fake, pause=0).sync_commons_crests()
    assert calls == []

    assert (await client.post("/api/catalog/sync-crests", headers=admin_headers)).status_code == 403


async def test_superadmin_envia_escudo_que_vale_em_todos_os_campeonatos(client, admin_headers, superadmin_headers):
    clubs = (await client.get("/api/catalog/clubs", headers=admin_headers)).json()
    sport = [c for c in clubs if c["name"] == "Sport"]
    assert {c["competition_code"] for c in sport} >= {"BSB", "PE1"}
    files = {"file": ("sport.png", png(), "image/png")}
    assert (await client.put(f"/api/catalog/clubs/{sport[0]['id']}/crest", files=files,
                             headers=admin_headers)).status_code == 403
    r = await client.put(f"/api/catalog/clubs/{sport[0]['id']}/crest", files=files, headers=superadmin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["crest"].startswith("/api/media/crests/")
    after = [c for c in (await client.get("/api/catalog/clubs", headers=admin_headers)).json() if c["name"] == "Sport"]
    assert len({c["crest"] for c in after}) == 1 and after[0]["crest"] == r.json()["crest"]
    assert (await client.get(after[0]["crest"])).status_code == 200
    bad = {"file": ("x.png", b"nao e imagem", "image/png")}
    assert (await client.put(f"/api/catalog/clubs/{sport[0]['id']}/crest", files=bad,
                             headers=superadmin_headers)).status_code == 422
