"""Sorteio de times — serviço puro (sem banco), determinístico pela seed.

Regras (ver plano, seção 0 e "Regras do sorteio"):
 1. Goleiros fixos são separados dos jogadores de linha.
 2. N = floor(linha / 5) (ou o nº escolhido pelo admin). Mínimo 2 times; com 2 times,
    cada time precisa de goleiro fixo ou excedente (mínimo 12 jogadores) → "pelada normal".
    Com 3+ times é campeonato; time sem goleiro usa voluntário do time de fora.
 3. Grupos por posição principal, embaralhados (ou ordenados por nível, se equilibrar).
 4. Distribuição circular por posição até a cota 2 ZAG / 2 ALA / 1 ATA.
 5. Vagas sem jogador da posição: 1º quem tem a posição como secundária, depois jogadores
    sem posição definida, depois qualquer restante. Tudo registrado em `substitutions`.
 6. Excedentes (linha mod 5) vão no máximo um por time, só para times sem goleiro fixo,
    marcados como revezamento no gol: todo time é 5 na linha + 1 no gol. NÃO EXISTE RESERVA:
    nenhum time passa de 6 (5 + 1). Se sobrar gente que não cabe, o sorteio é recusado com a
    orientação de quantos faltam para fechar mais um time (ou de marcar "jogar com menos 1").
 7. Goleiro fixo é fixo na posição: pertence a um time que ficou só com 5 na linha (sem
    excedente revezando) quando há times assim em número igual ou menor que os goleiros. Se
    há mais times de 5 que goleiros, os goleiros ficam em `shared_goalkeepers` e a Tabela
    diz a qual time cada goleiro pertence em cada jogo. Se todos os times têm 6, avisa. Nível e velocidade de goleiro
    nunca entram no equilíbrio.
 8. "Equilibrar por nível e velocidade": força = nível + velocidade (1 a 5 cada, 3 se não
    informado). Dentro de cada posição, o mais forte disponível vai para o time mais fraco;
    vagas fora de posição e revezamento também vão primeiro para o mais fraco. No fim, trocas
    entre jogadores da mesma posição (e entre quem reveza) reduzem a diferença de força média
    entre os times, sem mudar a composição.
 9. A seed e o resultado são devolvidos para persistência/auditoria.
10. Sobra grande → `alternatives` para o admin decidir.
11. "Time com um a menos" (opção do sorteio): com 3+ times, se faltar só 1 jogador de linha
    para mais um time, ele é formado com um a menos e completado na hora por alguém do
    time que está de fora, em vez de sobrar gente.
"""
import random
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum

ALGORITHM_VERSION = "2.2"
DEFAULT_LEVEL = 3
DEFAULT_SPEED = 3

LINE_POSITIONS = ("ZAGUEIRO", "ALA", "ATACANTE")
GOALKEEPER = "GOLEIRO_FIXO"
TEAM_NAMES = [
    ("Verde", "#1f9d55"),
    ("Azul", "#2f6fdb"),
    ("Vermelho", "#e0443a"),
    ("Amarelo", "#f4c20d"),
    ("Preto", "#1f2937"),
    ("Branco", "#e5e7eb"),
    ("Laranja", "#ea580c"),
    ("Roxo", "#7c3aed"),
]


@dataclass(frozen=True)
class TeamIdentity:
    """Nome de time vindo do catálogo de clubes (campeonato escolhido no sorteio)."""

    name: str
    color: str
    abbr: str | None = None
    crest_path: str | None = None


class DrawError(ValueError):
    """Erro de regra do sorteio (mensagem pronta para exibir ao admin)."""


class Role(StrEnum):
    LINHA = "LINHA"
    GOLEIRO_FIXO = "GOLEIRO_FIXO"
    REVEZAMENTO = "REVEZAMENTO"  # excedente que reveza no gol


class FilledBy(StrEnum):
    PRIMARIA = "PRIMARIA"
    SECUNDARIA = "SECUNDARIA"
    SEM_POSICAO = "SEM_POSICAO"
    QUALQUER = "QUALQUER"


class Mode(StrEnum):
    PELADA_NORMAL = "PELADA_NORMAL"
    CAMPEONATO = "CAMPEONATO"


@dataclass(frozen=True)
class DrawPlayer:
    id: int
    name: str
    primary: str | None  # None = posição a definir
    secondary: str | None = None
    level: int | None = None
    speed: int | None = None

    @property
    def lvl(self) -> int:
        return self.level or DEFAULT_LEVEL

    @property
    def spd(self) -> int:
        return self.speed or DEFAULT_SPEED

    @property
    def strength(self) -> int:
        """Força usada no equilíbrio: nível técnico e velocidade com o mesmo peso."""
        return self.lvl + self.spd


@dataclass(frozen=True)
class DrawConfig:
    line_per_team: int = 5
    balance_by_skill: bool = False
    extra_team_threshold: int = 3
    allow_short_team: bool = False

    @property
    def composition(self) -> dict[str, int]:
        """2/2/1 para 5 na linha; proporcional para outros tamanhos (mín. 1 atacante)."""
        n = self.line_per_team
        if n == 5:
            return {"ZAGUEIRO": 2, "ALA": 2, "ATACANTE": 1}
        zag = max(1, round(n * 0.4))
        ala = max(1, round(n * 0.4))
        ata = max(1, n - zag - ala)
        while zag + ala + ata > n:
            ala -= 1
        return {"ZAGUEIRO": zag, "ALA": ala, "ATACANTE": ata}


@dataclass
class TeamSlot:
    player_id: int
    name: str
    position: str  # posição em que foi escalado (ou GOLEIRO_FIXO)
    role: Role
    filled_by: FilledBy
    level: int
    speed: int

    @property
    def strength(self) -> int:
        return self.level + self.speed


@dataclass
class Team:
    index: int
    name: str
    color: str
    players: list[TeamSlot] = field(default_factory=list)
    abbr: str | None = None  # sigla oficial do clube (catálogo)
    crest_path: str | None = None  # escudo em media_files (catálogo)

    @property
    def has_fixed_gk(self) -> bool:
        return any(p.role == Role.GOLEIRO_FIXO for p in self.players)

    @property
    def has_rotation_gk(self) -> bool:
        return any(p.role == Role.REVEZAMENTO for p in self.players)

    @property
    def line_count(self) -> int:
        return sum(1 for p in self.players if p.role != Role.GOLEIRO_FIXO)

    def _line(self) -> list[TeamSlot]:
        return [p for p in self.players if p.role != Role.GOLEIRO_FIXO]

    @property
    def level_sum(self) -> int:
        return sum(p.level for p in self._line())

    @property
    def speed_sum(self) -> int:
        return sum(p.speed for p in self._line())

    @property
    def strength_sum(self) -> int:
        return sum(p.strength for p in self._line())

    @property
    def strength_avg(self) -> float:
        """Força média por jogador de linha (compara times de 4, 5 e 6)."""
        line = self._line()
        return sum(p.strength for p in line) / len(line) if line else 0.0


@dataclass
class Substitution:
    player_id: int
    name: str
    team_index: int
    position: str
    filled_by: FilledBy


@dataclass
class Alternative:
    num_teams: int
    line_sizes: list[int]
    mode: Mode
    description: str


@dataclass
class DrawResult:
    seed: int
    algorithm_version: str
    mode: Mode
    num_teams: int
    teams: list[Team]
    substitutions: list[Substitution]
    warnings: list[str]
    infos: list[str]
    alternatives: list[Alternative]
    shared_goalkeepers: list[int]  # goleiros fixos da pelada (sem time), regra 7
    reserves: list[int]  # sempre vazio (não existe reserva); mantido para sorteios antigos

    def to_dict(self) -> dict:
        data = asdict(self)
        for team, raw in zip(self.teams, data["teams"], strict=True):
            raw.update(
                has_fixed_gk=team.has_fixed_gk,
                uses_volunteer_gk=self.mode == Mode.CAMPEONATO and not team.has_fixed_gk
                and not team.has_rotation_gk and len(self.shared_goalkeepers) < 2,
                line_count=team.line_count,
                level_sum=team.level_sum,
                speed_sum=team.speed_sum,
                strength_sum=team.strength_sum,
                strength_avg=round(team.strength_avg, 2),
            )
        return data


# ---------------------------------------------------------------- helpers


def _order_candidates(players: list[DrawPlayer], rng: random.Random, balance: bool) -> list[DrawPlayer]:
    shuffled = list(players)
    rng.shuffle(shuffled)
    if balance:
        # estável: empates de força mantêm a ordem aleatória acima
        shuffled.sort(key=lambda p: p.strength, reverse=True)
    return shuffled


def _line_sizes(line_total: int, num_teams: int, per_team: int) -> list[int]:
    """Tamanho de linha alvo por time, SEM excedentes (no máximo `per_team`)."""
    if num_teams * per_team <= line_total:
        return [per_team] * num_teams
    base, rest = divmod(line_total, num_teams)
    return [base + 1 if i < rest else base for i in range(num_teams)]


def _quotas(sizes: list[int], config: DrawConfig) -> list[dict[str, int]]:
    """Cota por posição de cada time; times menores perdem vaga de ATA, depois ALA, depois ZAG."""
    quotas = []
    for size in sizes:
        q = dict(config.composition)
        deficit = config.line_per_team - size
        order = ["ATACANTE", "ALA", "ZAGUEIRO"]
        i = 0
        while deficit > 0 and any(q.values()):
            pos = order[i % 3]
            if q[pos] > 0:
                q[pos] -= 1
                deficit -= 1
            i += 1
        quotas.append(q)
    return quotas


def _plan(line_total: int, goalkeepers: int, num_teams: int, per_team: int) -> tuple[list[int], int, int]:
    """(linha base por time, excedentes que revezam no gol, reservas).

    Cada time tem no máximo `per_team` na linha + 1 no gol. Com um goleiro fixo por time,
    ninguém reveza; senão (goleiros da pelada, regra 7) cada time pode ter um excedente
    revezando. O que passar disso fica de reserva.
    """
    sizes = _line_sizes(line_total, num_teams, per_team)
    surplus = line_total - sum(sizes)
    rotation = min(surplus, 0 if goalkeepers == num_teams else num_teams)
    return sizes, rotation, surplus - rotation


def _explain_surplus(line_total: int, n: int, bench: int, config: DrawConfig) -> str:
    """Mensagem para quando sobra gente que não cabe em 5 na linha + 1 no gol (reserva não existe)."""
    per = config.line_per_team
    text = (
        f"Sobram {bench} jogador(es) de linha: com {n} times cada um fecha no máximo {per} na linha + 1 no gol, "
        "e não existe reserva."
    )
    nxt = n + 1
    short = 1 if nxt >= 3 else 0  # "jogar com menos 1" só vale para campeonato (3+ times)
    missing = nxt * per - line_total
    if config.allow_short_team and short:
        missing -= 1
    if missing <= 0:
        return text + f" Escolha {nxt} times."
    hints = []
    if not config.allow_short_team and short and missing == 1:
        hints.append(f"marque \"Jogar com menos 1\" para formar {nxt} times")
    else:
        hints.append(f"confirme mais {missing} jogador(es) de linha para fechar {nxt} times")
        if not config.allow_short_team and short and missing - 1 > 0:
            hints.append(f"com \"Jogar com menos 1\" faltam só {missing - 1}")
    hints.append(f"ou tire {bench} da lista de confirmados")
    joined = ", ".join(hints)
    return f"{text} {joined[0].upper()}{joined[1:]}."


@dataclass
class PreviewOption:
    """Saída possível quando a lista não fecha. `kind`: SHORT (jogar com menos 1), TEAMS (escolher nº de times), INFO."""

    kind: str
    label: str
    num_teams: int | None = None
    allow_short_team: bool = False


@dataclass
class DrawPreview:
    """Situação da lista ANTES de sortear: fecha, sobra gente ou falta gente (sem sortear nada)."""

    status: str  # OK | SOBRA | FALTA
    line: int
    goalkeepers: int
    teams: int
    team_sizes: list[int]  # jogadores por time (linha + gol) quando fecha
    headline: str
    detail: str
    options: list[PreviewOption]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def preview(line_total: int, goalkeepers: int, config: DrawConfig) -> DrawPreview:
    """Mesmas contas do `run_draw`, sem sortear: diz se a lista fecha e o que fazer quando não fecha."""
    per = config.line_per_team
    base = dict(line=line_total, goalkeepers=goalkeepers)
    auto_n = line_total // per
    n = auto_n
    if config.allow_short_team and auto_n + 1 >= 3 and line_total >= (auto_n + 1) * per - 1:
        n = auto_n + 1
    if n < 2 or (n == 2 and min(goalkeepers, 2) + _plan(line_total, goalkeepers, 2, per)[1] < 2):
        total = line_total + goalkeepers
        need = max(2 * per - line_total, 2 * per + 2 - total, 1)
        return DrawPreview(
            "FALTA", teams=0, team_sizes=[], headline=f"Faltam {_plural(need, 'jogador', 'jogadores')} para formar 2 times",
            detail=f"Para 2 times precisa de {2 * per} na linha e um goleiro para cada gol (fixo ou alguém que reveza).",
            options=[], **base)
    sizes, rotation, bench = _plan(line_total, goalkeepers, n, per)
    if bench:
        nxt = n + 1
        short_ok = nxt >= 3
        missing = nxt * per - line_total - (1 if config.allow_short_team and short_ok else 0)
        options: list[PreviewOption] = []
        if missing <= 0:
            options.append(PreviewOption("TEAMS", f"Fazer {nxt} times", num_teams=nxt, allow_short_team=config.allow_short_team))
        elif missing == 1 and short_ok and not config.allow_short_team:
            options.append(PreviewOption("SHORT", f"Jogar com menos 1 e fazer {nxt} times", allow_short_team=True))
        else:
            hint = f"Confirmar mais {_plural(missing, 'jogador', 'jogadores')} de linha para fechar {nxt} times"
            if short_ok and not config.allow_short_team and missing == 2:
                hint += " (ou 1 se jogar com menos 1)"
            options.append(PreviewOption("INFO", hint))
        options.append(PreviewOption("INFO", f"Ou tirar {_plural(bench, 'jogador', 'jogadores')} da lista"))
        return DrawPreview(
            "SOBRA", teams=n, team_sizes=[], headline=f"Não fecha: sobra{'m' if bench > 1 else ''} {_plural(bench, 'jogador', 'jogadores')}",
            detail=f"Com {n} times, cada um tem no máximo {per} na linha + 1 no gol. Não existe reserva.",
            options=options, **base)
    owners = n - rotation
    keepers = owners if goalkeepers and goalkeepers >= owners else 0
    totals = [s + (1 if i < rotation or keepers else 0) for i, s in enumerate(sizes)]
    same = len(set(totals)) == 1
    headline = f"Fecha {n} times de {totals[0]} jogadores" if same else f"Fecha {n} times ({'/'.join(map(str, sorted(totals, reverse=True)))} jogadores)"
    shorts = sum(1 for s in sizes if s < per)
    detail = f"{per} na linha + 1 no gol em cada time." if not shorts else (
        f"{_plural(shorts, 'time joga', 'times jogam')} com {per - 1} na linha; alguém do time de fora completa na hora.")
    return DrawPreview("OK", teams=n, team_sizes=totals, headline=headline, detail=detail, options=[], **base)


@dataclass
class Scenario:
    """Quantos jogadores de linha fecham `teams` times (`short`: só fecha com "jogar com menos 1")."""

    teams: int
    short: bool
    lines: list[int]


def scenarios(goalkeepers: int, config: DrawConfig, max_teams_shown: int = 6) -> list[Scenario]:
    """Tabela de cenários para um nº de goleiros fixos.

    Força bruta sobre o próprio `preview`: a tabela nunca discorda da faixa de situação da rodada.
    """
    per = config.line_per_team
    plain = replace(config, allow_short_team=False)
    short = replace(config, allow_short_team=True)
    rows: dict[tuple[int, bool], list[int]] = {}
    for line in range(max_teams_shown * per + max_teams_shown + 1):
        p = preview(line, goalkeepers, plain)
        key: tuple[int, bool] | None = (p.teams, False) if p.status == "OK" else None
        if key is None:
            s = preview(line, goalkeepers, short)
            key = (s.teams, True) if s.status == "OK" else None
        if key and key[0] <= max_teams_shown:
            rows.setdefault(key, []).append(line)
    return [Scenario(t, sh, lines) for (t, sh), lines in sorted(rows.items())]


def _describe(num_teams: int, sizes: list[int], per_team: int, reserves: int) -> str:
    mode = "pelada normal" if num_teams == 2 else "campeonato"
    sizes_txt = "/".join(str(s) for s in sizes)
    short = sum(1 for s in sizes if s < per_team)
    extra = f", {short} time(s) completado(s) por voluntário" if short else ""
    bench = f", {reserves} reserva(s)" if reserves else ""
    return f"{num_teams} times ({sizes_txt} na linha) — {mode}{extra}{bench}"


def _imbalance(teams: list[Team]) -> tuple[float, float]:
    """(maior - menor força média, variância): quanto menor, mais equilibrado."""
    avgs = [t.strength_avg for t in teams]
    mean = sum(avgs) / len(avgs)
    return max(avgs) - min(avgs), sum((a - mean) ** 2 for a in avgs)


def _swappable(a: TeamSlot, b: TeamSlot) -> bool:
    if a.role != b.role or a.role == Role.GOLEIRO_FIXO or a.strength == b.strength:
        return False
    return a.role == Role.REVEZAMENTO or a.position == b.position


def _refine_balance(teams: list[Team], max_steps: int = 100) -> None:
    """Melhor troca por vez (mesma posição, mesmo papel) até não haver ganho. Determinístico."""
    for _ in range(max_steps):
        current = _imbalance(teams)
        best: tuple[tuple[float, float], int, int, int, int] | None = None
        for i, ti in enumerate(teams):
            for j in range(i + 1, len(teams)):
                tj = teams[j]
                for x, a in enumerate(ti.players):
                    for y, b in enumerate(tj.players):
                        if not _swappable(a, b):
                            continue
                        ti.players[x], tj.players[y] = b, a
                        score = _imbalance(teams)
                        ti.players[x], tj.players[y] = a, b
                        if score < (best[0] if best else current):
                            best = (score, i, x, j, y)
        if best is None:
            return
        _, i, x, j, y = best
        teams[i].players[x], teams[j].players[y] = teams[j].players[y], teams[i].players[x]


def max_teams(line_total: int, per_team: int) -> int:
    return -(-line_total // per_team)  # ceil


def suggest_alternatives(line_total: int, config: DrawConfig, goalkeepers: int = 0) -> list[Alternative]:
    """Formações possíveis quando a sobra é grande (regra 10)."""
    per = config.line_per_team
    n = line_total // per
    rest = line_total - n * per
    if n < 2 or rest < config.extra_team_threshold:
        return []
    options = []
    min_championship = 3 * per - (1 if config.allow_short_team else 0)
    for teams in (n, n + 1):
        if teams > max_teams(line_total, per) or (teams >= 3 and line_total < min_championship):
            continue  # campeonato exige ao menos 3 times completos de linha (15 jogadores)
        base, rotation, reserves = _plan(line_total, goalkeepers, teams, per)
        if reserves:
            continue  # reserva não existe: formação que deixa gente de fora não é opção
        # o revezamento vai para os times sem goleiro fixo, que ficam no fim da lista
        sizes = [s + (1 if i >= teams - rotation else 0) for i, s in enumerate(base)]
        mode = Mode.PELADA_NORMAL if teams == 2 else Mode.CAMPEONATO
        options.append(Alternative(teams, sizes, mode, _describe(teams, sizes, per, reserves)))
    return options


# ---------------------------------------------------------------- sorteio


def run_draw(
    players: list[DrawPlayer],
    config: DrawConfig,
    seed: int,
    num_teams: int | None = None,
    team_pool: list[TeamIdentity] | None = None,
) -> DrawResult:
    if len({p.id for p in players}) != len(players):
        raise DrawError("Jogador repetido na lista de confirmados")
    rng = random.Random(seed)
    per = config.line_per_team

    # Entrada ordenada por id: o resultado depende só da seed, não da ordem recebida
    players = sorted(players, key=lambda p: p.id)
    goalkeepers = [p for p in players if p.primary == GOALKEEPER]
    line = [p for p in players if p.primary != GOALKEEPER]
    total_line = len(line)

    # 2. Número de times
    auto_n = total_line // per
    # Com a opção "time com um a menos", um time de campeonato pode ter per - 1 na linha (regra 11)
    min_championship = 3 * per - (1 if config.allow_short_team else 0)
    if num_teams is None:
        n = auto_n
        if config.allow_short_team and auto_n + 1 >= 3 and total_line >= (auto_n + 1) * per - 1:
            n = auto_n + 1
    else:
        n = num_teams
        if n > max_teams(total_line, per):
            raise DrawError(f"Jogadores de linha insuficientes para {n} times ({total_line} confirmados)")
    if n >= 3 and total_line < min_championship:
        raise DrawError(f"Campeonato exige ao menos {min_championship} jogadores de linha (há {total_line}).")
    if n < 2:
        raise DrawError(
            f"São necessários ao menos {2 * per} jogadores de linha para 2 times "
            f"(há {total_line} de linha e {len(goalkeepers)} goleiro(s) fixo(s))."
        )

    sizes, rotation, bench = _plan(total_line, len(goalkeepers), n, per)
    if n == 2 and min(len(goalkeepers), 2) + rotation < 2:
        raise DrawError(
            "Para 2 times cada um precisa de um goleiro (fixo ou jogador a mais para revezar): "
            f"são necessários no mínimo {2 * per + 2} jogadores. Há {total_line} de linha e "
            f"{len(goalkeepers)} goleiro(s) fixo(s)."
        )

    if bench:
        raise DrawError(_explain_surplus(total_line, n, bench, config))

    if team_pool:
        if len(team_pool) < n:
            raise DrawError(f"O campeonato escolhido tem só {len(team_pool)} clubes para {n} times.")
        # Gerador separado: escolher os clubes não altera o sorteio dos jogadores (mesma seed, mesmos times)
        clubs = random.Random(f"{seed}-clubes").sample(sorted(team_pool, key=lambda c: c.name), n)
        teams = [Team(i, c.name, c.color, abbr=c.abbr, crest_path=c.crest_path) for i, c in enumerate(clubs)]
    else:
        teams = [Team(i, *TEAM_NAMES[i % len(TEAM_NAMES)]) for i in range(n)]
    quotas = _quotas(sizes, config)
    substitutions: list[Substitution] = []
    warnings: list[str] = []
    infos: list[str] = []

    # 6. Reserva não existe: quem não cabe em 5 + 1 impede o sorteio (ver `_explain_surplus`)
    reserves: list[DrawPlayer] = []

    # 3. Grupos por posição
    groups = {pos: _order_candidates([p for p in line if p.primary == pos], rng, config.balance_by_skill)
              for pos in LINE_POSITIONS}
    no_position = _order_candidates([p for p in line if p.primary is None], rng, config.balance_by_skill)
    if no_position:
        infos.append(
            f"{len(no_position)} jogador(es) sem posição jogam onde faltava: "
            + ", ".join(p.name for p in sorted(no_position, key=lambda p: p.name))
        )

    def place(team: Team, p: DrawPlayer, position: str, filled_by: FilledBy, role: Role = Role.LINHA) -> None:
        team.players.append(TeamSlot(p.id, p.name, position, role, filled_by, p.lvl, p.spd))

    # Posições em falta: quem as tem como secundária vai para o fim da fila da própria
    # posição, para sobrar e cobrir a falta (regra 5)
    need = {pos: sum(q[pos] for q in quotas) for pos in LINE_POSITIONS}
    scarce = {pos for pos in LINE_POSITIONS if len(groups[pos]) < need[pos]}
    if scarce:
        for pos in LINE_POSITIONS:
            groups[pos].sort(key=lambda p: p.secondary in scarce)  # sort estável

    # 4. Distribuição circular por posição. Equilibrando, a cada rodada o time mais fraco
    # (menor soma de força) escolhe primeiro e leva o mais forte que sobrou na posição.
    offset = rng.randrange(n)
    missing: dict[str, list[int]] = {pos: [] for pos in LINE_POSITIONS}
    for pos in LINE_POSITIONS:
        pool = groups[pos]
        rounds = max(q[pos] for q in quotas)
        for r in range(rounds):
            order = [(offset + i) % n for i in range(n)]
            if config.balance_by_skill:
                order.sort(key=lambda t: teams[t].strength_sum)  # estável: empate segue o offset
            for t in order:
                if quotas[t][pos] > r:
                    if pool:
                        place(teams[t], pool.pop(0), pos, FilledBy.PRIMARIA)
                    else:
                        missing[pos].append(t)
        offset = (offset + 1) % n

    # 5. Vagas sem jogador da posição
    leftovers = [p for pos in LINE_POSITIONS for p in groups[pos]]
    leftovers = _order_candidates(leftovers, rng, config.balance_by_skill)
    for pos in sorted(LINE_POSITIONS, key=lambda p: -len(missing[p])):
        if config.balance_by_skill:
            missing[pos].sort(key=lambda t: teams[t].strength_sum)  # o mais fraco recebe primeiro
        for t in missing[pos]:
            candidate, how = None, None
            for p in leftovers:
                if p.secondary == pos:
                    candidate, how = p, FilledBy.SECUNDARIA
                    break
            if candidate is None and no_position:
                candidate, how = no_position[0], FilledBy.SEM_POSICAO
            if candidate is None and leftovers:
                candidate, how = leftovers[0], FilledBy.QUALQUER
            if candidate is None:
                continue  # impossível: total de vagas ≤ jogadores de linha
            (no_position if how == FilledBy.SEM_POSICAO else leftovers).remove(candidate)
            place(teams[t], candidate, pos, how)
            substitutions.append(Substitution(candidate.id, candidate.name, t, pos, how))

    # 6/7. Excedentes revezam no gol (os times mais fracos primeiro); os times que ficam com só 5 na linha
    # são os candidatos a dono do goleiro fixo. Goleiro fixo é da posição, não do time: só ganha time quando
    # há times de 5 suficientes para todos os goleiros; senão agarra para quem estiver em campo (por partida).
    team_order = list(range(n))
    rng.shuffle(team_order)
    extras = _order_candidates(leftovers + no_position, rng, config.balance_by_skill)
    receivers = list(team_order)
    if config.balance_by_skill:
        receivers.sort(key=lambda t: teams[t].strength_sum)
    assert len(extras) <= len(receivers), "excedentes além de 5 + 1 deveriam ter virado reserva"
    receivers = receivers[: len(extras)]
    owners = [t for t in team_order if t not in receivers]

    shared: list[DrawPlayer] = []
    if goalkeepers and len(goalkeepers) >= len(owners):
        gk_pool = list(goalkeepers)
        rng.shuffle(gk_pool)
        for t, gk in zip(owners, gk_pool, strict=False):
            place(teams[t], gk, GOALKEEPER, FilledBy.PRIMARIA, Role.GOLEIRO_FIXO)
        shared = sorted(gk_pool[len(owners):], key=lambda p: p.name)
    elif goalkeepers:
        shared = sorted(goalkeepers, key=lambda p: p.name)
    if goalkeepers and not owners:
        missing_players = (n + 1) * per - (1 if config.allow_short_team else 0) - total_line
        need_more = f"Faltam {missing_players} de linha para {n + 1} times, ou " if missing_players > 0 else "Escolha mais times, ou "
        infos.append(
            f"{', '.join(g.name for g in goalkeepers)} agarra para todos os times, porque todos já têm +1 no gol. "
            + need_more + "a rodada não precisa de goleiro fixo."
        )

    # 6. Excedentes: no máximo um por time, só para quem não tem goleiro fixo
    for t, p in zip(receivers, extras, strict=True):
        position = p.primary or "ALA"
        how = FilledBy.PRIMARIA if p.primary else FilledBy.SEM_POSICAO
        place(teams[t], p, position, how, Role.REVEZAMENTO)

    # Times sem goleiro (com 2+ goleiros da pelada, as duas metas de cada partida estão cobertas)
    mode = Mode.PELADA_NORMAL if n == 2 else Mode.CAMPEONATO
    if mode == Mode.PELADA_NORMAL:
        infos.append("2 times: pelada normal, sem campeonato.")
    short = [t for t in teams if t.line_count < per]
    if short:
        infos.append(
            ", ".join(f"Time {t.name}" for t in short)
            + f" joga com {per - 1} na linha: alguém do time que está de fora completa na hora."
        )

    alternatives = suggest_alternatives(total_line, config, len(goalkeepers)) if num_teams is None else []
    if alternatives:
        infos.append("Há outras formações possíveis com esta lista.")

    if config.balance_by_skill:
        _refine_balance(teams)
        team_of = {s.player_id: team.index for team in teams for s in team.players}
        for sub in substitutions:
            sub.team_index = team_of[sub.player_id]

    for team in teams:
        order = {pos: i for i, pos in enumerate((GOALKEEPER, *LINE_POSITIONS))}
        team.players.sort(key=lambda s: (s.role == Role.REVEZAMENTO, order[s.position], s.name))

    return DrawResult(
        seed=seed,
        algorithm_version=ALGORITHM_VERSION,
        mode=mode,
        num_teams=n,
        teams=teams,
        substitutions=substitutions,
        warnings=warnings,
        infos=infos,
        alternatives=alternatives,
        shared_goalkeepers=[g.id for g in shared],
        reserves=[p.id for p in reserves],
    )


def new_seed() -> int:
    return random.SystemRandom().randrange(1, 2**31)
