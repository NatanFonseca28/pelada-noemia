"""Reordenar os jogos da fase de grupos a partir de um primeiro jogo escolhido (regra pura, sem banco).

O mesário pode trocar qual será o primeiro jogo; o resto da fase de grupos é reorganizado para cansar menos:
 1. Nenhum time joga 3 seguidos (se der).
 2. O mínimo de jogos seguidos (time que acabou de jogar e entra de novo).
 3. Descanso parecido entre os times (a maior espera de um time é a menor possível).
 4. Empate: o mais perto possível da ordem anterior.
A volta de um confronto (ida e volta) nunca vem antes da ida. O mata-mata não muda.
"""
from dataclasses import dataclass

NODE_LIMIT = 30_000  # busca exaustiva para até ~12 jogos; acima, a melhor achada dentro do limite


@dataclass(frozen=True)
class Game:
    id: int
    home: int
    away: int
    leg: int = 1

    @property
    def teams(self) -> tuple[int, int]:
        return (self.home, self.away)

    @property
    def pair(self) -> frozenset[int]:
        return frozenset(self.teams)


def _cost(order: list[Game]) -> tuple[int, int, int]:
    """(jogos em que alguém faz o 3º seguido, jogos seguidos, maior espera de um time)."""
    streak: dict[int, int] = {}
    triples = backs = 0
    last: dict[int, int] = {}
    worst_wait = 0
    prev: set[int] = set()
    for i, g in enumerate(order):
        for t in g.teams:
            streak[t] = streak.get(t, 0) + 1 if t in prev else 1
            if streak[t] == 2:
                backs += 1
            elif streak[t] >= 3:
                triples += 1
            if t in last:
                worst_wait = max(worst_wait, i - last[t] - 1)
            last[t] = i
        prev = set(g.teams)
    return triples, backs, worst_wait


def reorder(games: list[Game], first_id: int, node_limit: int = NODE_LIMIT) -> list[int]:
    """Nova ordem (ids) dos jogos de grupo, começando por `first_id`."""
    by_id = {g.id: g for g in games}
    if first_id not in by_id:
        raise ValueError("jogo inexistente")
    first = by_id[first_id]
    # a volta escolhida para abrir leva a ida junto para antes? Não: abrir com a volta troca os papéis
    # (ela vira a "ida" para fins de ordem).
    rank = {g.id: i for i, g in enumerate(games)}
    legs: dict[frozenset[int], list[Game]] = {}
    for g in sorted(games, key=lambda g: (g.leg, rank[g.id])):
        legs.setdefault(g.pair, []).append(g)
    if first.leg != 1:
        lst = legs[first.pair]
        lst.remove(first)
        lst.insert(0, first)

    best: list[Game] | None = None
    best_key: tuple | None = None
    nodes = 0
    order = [first]
    used = {first.id}

    def available() -> list[Game]:
        out = []
        for lst in legs.values():
            nxt = next((g for g in lst if g.id not in used), None)
            if nxt is not None:
                out.append(nxt)
        # primeiro quem não acabou de jogar; depois quem está há mais tempo parado
        last_played: dict[int, int] = {}
        for i, g in enumerate(order):
            for t in g.teams:
                last_played[t] = i
        return sorted(out, key=lambda g: (len(set(g.teams) & set(order[-1].teams)),
                                          sum(last_played.get(t, -1) for t in g.teams), rank[g.id]))

    def dfs() -> None:
        nonlocal best, best_key, nodes
        nodes += 1
        partial = _cost(order)[:2]
        if best_key is not None and partial > best_key[:2]:
            return
        if len(order) == len(games):
            key = (*_cost(order), [rank[g.id] for g in order])
            if best_key is None or key < best_key:
                best, best_key = list(order), key
            return
        if nodes > node_limit and best is not None:
            return
        for g in available():
            order.append(g)
            used.add(g.id)
            dfs()
            used.discard(g.id)
            order.pop()

    dfs()
    assert best is not None
    return [g.id for g in best]


def fatigue(games: list[Game]) -> tuple[int, int, int]:
    return _cost(games)
