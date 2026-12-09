"""Goleiro na súmula (goleiro da pelada pode fazer gol e dar assistência) e troca do goleiro do time."""
import uuid

import pytest

from tests.api.test_rounds import confirm_all, make_players, new_round

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _tournament_with_shared_gk(client, h, date):
    ids = await make_players(client, h, 15, 1)  # 3 times de 5 + 1 goleiro da pelada (agarra para todos)
    rid = await new_round(client, h, date)
    await confirm_all(client, h, rid, ids)
    d = (await client.post(f"/api/rounds/{rid}/draw", json={}, headers=h)).json()
    assert len(d["shared_goalkeepers"]) == 1
    await client.post(f"/api/rounds/{rid}/lock", headers=h)
    code = (await client.get(f"/api/rounds/{rid}/tournament/formats", headers=h)).json()["options"][0]["code"]
    t = (await client.post(f"/api/rounds/{rid}/tournament", json={"format_code": code}, headers=h)).json()
    return rid, d["shared_goalkeepers"][0]["player_id"], t


async def test_goleiro_da_pelada_entra_na_sumula_e_faz_gol(client, admin_headers):
    _rid, gk, t = await _tournament_with_shared_gk(client, admin_headers, "2026-12-23")
    m = next(x for x in t["matches"] if x["goalkeepers"])
    side = m["goalkeepers"][0]["team_id"]
    other = m["away"]["id"] if side == m["home"]["id"] else m["home"]["id"]
    sheet = (await client.get(f"/api/matches/{m['id']}/events", headers=admin_headers)).json()
    keeper = [p for p in sheet["rosters"][str(side)] if p["player_id"] == gk]
    assert keeper and keeper[0]["role"] == "GOLEIRO_PELADA"
    assert all(p["player_id"] != gk for p in sheet["rosters"][str(other)])

    mate = next(p["player_id"] for p in sheet["rosters"][str(side)] if p["player_id"] != gk)
    goal = {"client_event_id": str(uuid.uuid4()), "type": "GOL", "team_id": side, "player_id": gk,
            "assist_player_id": mate}
    r = await client.post(f"/api/matches/{m['id']}/events", json=goal, headers=admin_headers)
    assert r.status_code in (200, 201), r.text
    assist = {"client_event_id": str(uuid.uuid4()), "type": "GOL", "team_id": side, "player_id": mate,
              "assist_player_id": gk}
    assert (await client.post(f"/api/matches/{m['id']}/events", json=assist, headers=admin_headers)).status_code in (200, 201)
    # pelo outro lado ele não pode marcar nesta partida
    wrong = {"client_event_id": str(uuid.uuid4()), "type": "GOL", "team_id": other, "player_id": gk}
    assert (await client.post(f"/api/matches/{m['id']}/events", json=wrong, headers=admin_headers)).status_code == 422


async def test_trocar_goleiro_do_time_com_times_travados(client, admin_headers, jogador_headers):
    rid, gk, _t = await _tournament_with_shared_gk(client, admin_headers, "2026-12-30")
    detail = (await client.get(f"/api/rounds/{rid}", headers=admin_headers)).json()
    team = detail["teams"][0]
    new_gk = team["players"][0]["player_id"]

    url = f"/api/rounds/{rid}/teams/{team['id']}/goalkeeper"
    assert (await client.put(url, json={"player_id": new_gk}, headers=jogador_headers)).status_code == 403
    r = await client.put(url, json={"player_id": new_gk}, headers=admin_headers)
    assert r.status_code == 200, r.text
    team = next(x for x in r.json()["teams"] if x["id"] == team["id"])
    assert team["has_fixed_gk"] and [p["player_id"] for p in team["players"] if p["role"] == "GOLEIRO_FIXO"] == [new_gk]

    # outro do time assume o gol: o anterior volta para a linha
    other = next(p["player_id"] for p in team["players"] if p["player_id"] != new_gk)
    team = next(x for x in (await client.put(url, json={"player_id": other}, headers=admin_headers)).json()["teams"]
                if x["id"] == team["id"])
    roles = {p["player_id"]: p["role"] for p in team["players"]}
    assert roles[other] == "GOLEIRO_FIXO" and roles[new_gk] == "LINHA"

    # sem goleiro próprio: o goleiro da pelada volta a cobrir
    team = next(x for x in (await client.put(url, json={"player_id": None}, headers=admin_headers)).json()["teams"]
                if x["id"] == team["id"])
    assert not team["has_fixed_gk"] and all(p["role"] == "LINHA" for p in team["players"])

    # jogador de fora do time é recusado
    r = await client.put(url, json={"player_id": gk}, headers=admin_headers)
    assert r.status_code == 422
