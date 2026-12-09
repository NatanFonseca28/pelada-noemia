"""Reordenar a fase de grupos a partir do primeiro jogo escolhido."""
from itertools import combinations

from app.domain.formats import round_robin
from app.domain.schedule import Game, fatigue, reorder


def games_for(n: int, legs: int = 1) -> list[Game]:
    rr = round_robin(list(range(n)))
    out = [Game(i + 1, h, a, 1) for i, (h, a) in enumerate(rr)]
    if legs == 2:
        out += [Game(len(rr) + i + 1, a, h, 2) for i, (h, a) in enumerate(rr)]
    return out


def check(games: list[Game], first: int) -> list[Game]:
    ids = reorder(games, first)
    by = {g.id: g for g in games}
    order = [by[i] for i in ids]
    assert ids[0] == first and sorted(ids) == sorted(g.id for g in games)
    seen: set = set()
    for g in order:  # volta nunca antes da ida (salvo se a volta abriu)
        if g.leg == 2 and g.id != first:
            assert g.pair in seen or by[first].pair == g.pair
        seen.add(g.pair)
    return order


def test_qualquer_jogo_pode_abrir_e_todos_os_jogos_continuam():
    for n, legs in ((3, 1), (3, 2), (4, 1), (4, 2), (5, 1), (6, 1)):
        games = games_for(n, legs)
        for g in games:
            check(games, g.id)


def test_5_times_sem_jogo_seguido_e_4_times_no_minimo_possivel():
    for legs in (1, 2):
        for g in games_for(5, legs)[:3]:
            assert fatigue(check(games_for(5, legs), g.id))[:2] == (0, 0)
        # 4 times: depois de A×B e C×D todo jogo repete alguém → 2 seguidos é o mínimo
        for g in games_for(4, legs):
            assert fatigue(check(games_for(4, legs), g.id))[:2] == (0, 2)


def test_3_times_ninguem_joga_3_seguidos_na_ida_e_volta():
    games = games_for(3, 2)
    for g in games:
        assert fatigue(check(games, g.id))[0] == 0


def test_dois_grupos_intercalados_sem_seguido():
    a = [(h, a) for h, a in combinations([0, 2, 4], 2)]
    b = [(h, a) for h, a in combinations([1, 3, 5], 2)]
    games = [Game(i + 1, h, aw) for i, (h, aw) in enumerate(a + b)]
    order = check(games, 4)  # abre com um jogo do grupo B
    assert fatigue(order)[:2] == (0, 0)
