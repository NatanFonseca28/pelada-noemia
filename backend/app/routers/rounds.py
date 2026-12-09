from fastapi import APIRouter, status

from app.core.deps import AdminUser, CurrentUser, SessionDep, StaffUser
from app.core.errors import NotFoundError
from app.schemas.round import (
    AttendanceSet,
    ChargeSet,
    LateAddRequest,
    CheckinSet,
    DrawPreviewOut,
    DrawRequest,
    MoveRequest,
    PaidSet,
    RoundCreate,
    RoundDetail,
    RoundSummary,
    TeamClubRequest,
    TeamGoalkeeperRequest,
)
from app.services.callroll_service import CallRollService
from app.services.round_service import RoundService

router = APIRouter(prefix="/rounds", tags=["Rodadas e sorteio"])


@router.get("", response_model=list[RoundSummary])
async def list_rounds(user: CurrentUser, session: SessionDep):
    return await RoundService(session).list()


@router.get("/current", response_model=RoundDetail)
async def current_round(user: CurrentUser, session: SessionDep):
    """Rodada mais recente não encerrada (para confirmar presença e ver os times)."""
    service = RoundService(session)
    rnd = await service.current()
    if rnd is None:
        raise NotFoundError("Nenhuma rodada aberta")
    return await service.detail(rnd.id, user)


@router.get("/{round_id}", response_model=RoundDetail)
async def get_round(round_id: int, user: CurrentUser, session: SessionDep):
    return await RoundService(session).detail(round_id, user)


@router.post("", response_model=RoundDetail, status_code=status.HTTP_201_CREATED)
async def create_round(data: RoundCreate, admin: AdminUser, session: SessionDep):
    service = RoundService(session)
    rnd = await service.create(data.date, data.notes, admin)
    return await service.detail(rnd.id, admin)


@router.delete("/{round_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_round(round_id: int, admin: AdminUser, session: SessionDep, force: bool = False):
    """Exclui a rodada. Rodada já realizada (travada/encerrada) exige `force=true`: apaga também presenças,
    sorteios, times, campeonato, partidas e súmula. Mensalidades e caixa não são afetados."""
    await RoundService(session).delete(round_id, admin, force)


@router.get("/{round_id}/draw-preview", response_model=DrawPreviewOut)
async def draw_preview(round_id: int, admin: AdminUser, session: SessionDep, allow_short_team: bool = False):
    """Situação da lista antes de sortear: fecha, sobra ou falta gente, e o que fazer (não sorteia nada)."""
    return await RoundService(session).draw_preview(round_id, allow_short_team)


@router.put("/{round_id}/attendance/me", response_model=RoundDetail)
async def set_my_attendance(round_id: int, data: AttendanceSet, user: CurrentUser, session: SessionDep):
    """O próprio jogador confirma ou cancela presença (lista precisa estar aberta)."""
    service = RoundService(session)
    await service.set_my_attendance(round_id, data.confirmed, user, data.role)
    return await service.detail(round_id, user)


@router.put("/{round_id}/attendances/{player_id}", response_model=RoundDetail)
async def set_attendance(round_id: int, player_id: int, data: AttendanceSet, admin: AdminUser, session: SessionDep):
    """ADMIN adiciona/remove confirmados (ex.: diarista que avisou pelo WhatsApp)."""
    service = RoundService(session)
    await service.set_attendance(round_id, player_id, data.confirmed, admin, as_admin=True, role=data.role)
    return await service.detail(round_id, admin)


@router.put("/{round_id}/attendances/{player_id}/charge", status_code=status.HTTP_204_NO_CONTENT)
async def set_attendance_charge(round_id: int, player_id: int, data: ChargeSet, admin: AdminUser, session: SessionDep):
    """Tira (`charged=false`) ou devolve a diária de um diarista nesta rodada (vale também para rodada já jogada)."""
    await RoundService(session).set_charged(round_id, player_id, data.charged, admin)


@router.put("/{round_id}/attendances/{player_id}/paid", response_model=RoundDetail)
async def set_attendance_paid(round_id: int, player_id: int, data: PaidSet, admin: AdminUser, session: SessionDep):
    """ADMIN marca a diária antecipada do jogador nesta rodada como paga (ou desfaz)."""
    service = RoundService(session)
    await service.set_paid(round_id, player_id, data.paid, admin)
    return await service.detail(round_id, admin)


@router.delete("/{round_id}/attendances/{player_id}", response_model=RoundDetail)
async def clear_attendance(round_id: int, player_id: int, admin: AdminUser, session: SessionDep):
    """ADMIN volta o jogador para "sem resposta"."""
    service = RoundService(session)
    await service.clear_attendance(round_id, player_id, admin)
    return await service.detail(round_id, admin)


@router.post("/{round_id}/draw", response_model=RoundDetail)
async def draw(round_id: int, data: DrawRequest, admin: AdminUser, session: SessionDep):
    """Sorteia (ou refaz) os times. `num_teams` escolhe uma formação alternativa; `seed` reproduz um sorteio."""
    service = RoundService(session)
    await service.draw(round_id, data.num_teams, data.seed, admin, data.allow_short_team, data.competition)
    return await service.detail(round_id, admin)


@router.post("/{round_id}/late-add", response_model=RoundDetail)
async def late_add(round_id: int, data: LateAddRequest, admin: AdminUser, session: SessionDep):
    """Times travados: ADMIN põe num time quem chegou sem ter confirmado presença."""
    service = RoundService(session)
    await service.late_add(round_id, data.player_id, data.team_id, admin)
    return await service.detail(round_id, admin)


@router.post("/{round_id}/move", response_model=RoundDetail)
async def move_player(round_id: int, data: MoveRequest, admin: AdminUser, session: SessionDep):
    """Ajuste manual: mover jogador de time, trocar papel (revezamento/goleiro) ou tirar do time."""
    service = RoundService(session)
    await service.move(round_id, data.player_id, data.team_id, data.role, admin)
    return await service.detail(round_id, admin)


@router.put("/{round_id}/teams/{team_id}/club", response_model=RoundDetail)
async def set_team_club(round_id: int, team_id: int, data: TeamClubRequest, admin: AdminUser, session: SessionDep):
    """Escolhe na mão o clube de um time sorteado. Clube já usado por outro time: os dois trocam."""
    service = RoundService(session)
    await service.set_team_club(round_id, team_id, data.club_id, admin)
    return await service.detail(round_id, admin)


@router.put("/{round_id}/teams/{team_id}/goalkeeper", response_model=RoundDetail)
async def set_team_goalkeeper(round_id: int, team_id: int, data: TeamGoalkeeperRequest, admin: AdminUser,
                              session: SessionDep):
    """Troca o goleiro de um time (também com os times travados). `player_id` nulo: time sem goleiro próprio."""
    service = RoundService(session)
    await service.set_team_goalkeeper(round_id, team_id, data.player_id, admin)
    return await service.detail(round_id, admin)


def _status_route(action: str, summary: str):
    async def handler(round_id: int, admin: AdminUser, session: SessionDep):
        service = RoundService(session)
        await service.set_status(round_id, action, admin)
        return await service.detail(round_id, admin)

    router.add_api_route(f"/{{round_id}}/{action}", handler, methods=["POST"], response_model=RoundDetail,
                         summary=summary, name=f"round_{action}")


_status_route("open", "Abrir a lista de presença")
_status_route("close", "Fechar a lista de presença")
_status_route("lock", "Travar os times")
_status_route("unlock", "Destravar os times")


@router.put("/{round_id}/checkin/{player_id}", response_model=RoundDetail)
async def set_checkin(round_id: int, player_id: int, data: CheckinSet, user: StaffUser, session: SessionDep):
    """Chamada no local (admin ou mesário): PRESENTE, FALTOU ou null para desfazer. Recalcula os empréstimos."""
    await CallRollService(session).set_checkin(round_id, player_id, data.status, user)
    return await RoundService(session).detail(round_id, user)


@router.post("/{round_id}/checkin/all-present", response_model=RoundDetail)
async def all_present(round_id: int, user: StaffUser, session: SessionDep):
    """Marca como presentes todos os confirmados ainda não chamados."""
    await CallRollService(session).all_present(round_id, user)
    return await RoundService(session).detail(round_id, user)
