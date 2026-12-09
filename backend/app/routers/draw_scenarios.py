from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.core.deps import SessionDep, SuperAdminUser
from app.domain.draw import DrawConfig, scenarios
from app.repositories.settings_repo import SettingsRepository

router = APIRouter(prefix="/draw", tags=["Rodadas e sorteio"])


class ScenarioOut(BaseModel):
    teams: int
    short: bool  # só fecha com "jogar com menos 1"
    lines: list[int]  # quantidades de jogadores de linha que fecham este cenário
    line_min: int
    line_max: int


class ScenariosOut(BaseModel):
    per_team: int
    goalkeepers: int
    scenarios: list[ScenarioOut]


@router.get("/scenarios", response_model=ScenariosOut)
async def draw_scenarios(admin: SuperAdminUser, session: SessionDep, goalkeepers: int = Query(2, ge=0, le=8)):
    """Quantos jogadores de linha fecham cada cenário (2 times, 3 times, com menos 1…) para N goleiros fixos."""
    settings = await SettingsRepository(session).get_current()
    config = DrawConfig(line_per_team=settings.line_players_per_team)
    return ScenariosOut(
        per_team=config.line_per_team,
        goalkeepers=goalkeepers,
        scenarios=[ScenarioOut(teams=s.teams, short=s.short, lines=s.lines, line_min=min(s.lines),
                               line_max=max(s.lines)) for s in scenarios(goalkeepers, config)],
    )
