from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, File, UploadFile, status
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.deps import AdminUser, SessionDep, SuperAdminUser
from app.core.errors import ValidationError
from app.db.session import SessionLocal
from app.services import audit_service
from app.services.storage import read_limited
from app.services.team_catalog_service import TeamCatalogService

router = APIRouter(prefix="/catalog", tags=["Campeonatos do sorteio"])


class CompetitionOut(BaseModel):
    code: str
    name: str
    season: int | None
    clubs: int
    updated_at: datetime | None


class ClubOut(BaseModel):
    id: int
    competition_code: str
    name: str
    tla: str
    color: str
    crest: str | None


class SyncStarted(BaseModel):
    message: str


@router.get("/competitions", response_model=list[CompetitionOut])
async def competitions(admin: AdminUser, session: SessionDep):
    """Campeonatos disponíveis para dar nomes de clubes aos times do sorteio."""
    return await TeamCatalogService(session).competitions()


@router.get("/clubs", response_model=list[ClubOut])
async def clubs(admin: AdminUser, session: SessionDep, competition: str | None = None):
    """Clubes disponíveis para escolher, na mão, o clube de cada time sorteado."""
    rows = await TeamCatalogService(session).clubs(competition)
    return [ClubOut(id=c.id, competition_code=c.competition_code, name=c.name, tla=c.tla, color=c.color,
                    crest=c.crest) for c in rows]


@router.put("/clubs/{club_id}/crest", response_model=ClubOut)
async def upload_crest(club_id: int, admin: SuperAdminUser, session: SessionDep, file: UploadFile = File(...)):
    """Envia o escudo de um clube (JPG, PNG ou WEBP). Vale para o clube em todos os campeonatos."""
    content = await read_limited(file, get_settings().max_photo_mb * 1024 * 1024, "Imagem")
    c = await TeamCatalogService(session).set_uploaded_crest(club_id, content)
    await audit_service.record(session, user_id=admin.id, action="CREST_UPLOAD", entity="catalog_club", entity_id=c.id,
                               after={"name": c.name})
    await session.commit()
    return ClubOut(id=c.id, competition_code=c.competition_code, name=c.name, tla=c.tla, color=c.color, crest=c.crest)


async def _sync() -> None:
    async with SessionLocal() as session:
        await TeamCatalogService(session).sync()


async def _sync_commons() -> None:
    async with SessionLocal() as session:
        await TeamCatalogService(session).sync_commons_crests()


@router.post("/sync-crests", response_model=SyncStarted, status_code=status.HTTP_202_ACCEPTED)
async def sync_crests(admin: SuperAdminUser, session: SessionDep, background: BackgroundTasks):
    """Baixa do Wikimedia Commons os escudos de Série B, Série C e estaduais (alguns minutos, em segundo plano)."""
    await audit_service.record(session, user_id=admin.id, action="SYNC_CRESTS", entity="catalog", entity_id=0)
    await session.commit()
    background.add_task(_sync_commons)
    return SyncStarted(message="Baixando escudos em segundo plano. Leva alguns minutos.")


@router.post("/sync", response_model=SyncStarted, status_code=status.HTTP_202_ACCEPTED)
async def sync(admin: SuperAdminUser, session: SessionDep, background: BackgroundTasks):
    """Atualiza clubes e escudos do football-data.org (cerca de 1,5 min, em segundo plano)."""
    if not get_settings().football_data_token:
        raise ValidationError("Configure FOOTBALL_DATA_TOKEN no servidor para atualizar os campeonatos.")
    await audit_service.record(session, user_id=admin.id, action="SYNC", entity="catalog", entity_id=0)
    await session.commit()
    background.add_task(_sync)
    return SyncStarted(message="Atualização iniciada. Leva cerca de 1 minuto e meio.")
