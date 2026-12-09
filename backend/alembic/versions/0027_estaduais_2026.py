"""estaduais 2026 (elite e segunda divisão) como campeonatos do sorteio (cadastro próprio, escudo gerado)

Dados em alembic/data/estaduais_2026.json (pesquisados em federações, ge e Wikipédia em 2026-12).
Código do campeonato: UF + divisão (SP1 = Paulistão A1, SP2 = Paulista A2).

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-09
"""
import json
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

DATA = Path(__file__).resolve().parent.parent / "data" / "estaduais_2026.json"
FIRST = 3  # depois de Série A, B e C
INTERNATIONAL_OFFSET = 100  # campeonatos do football-data.org (exceto a Série A) vão para o fim do seletor

competitions = sa.table("catalog_competitions", sa.column("code", sa.String), sa.column("name", sa.String),
                        sa.column("season", sa.SmallInteger), sa.column("sort_order", sa.SmallInteger),
                        sa.column("updated_at", sa.DateTime(timezone=True)))
clubs = sa.table("catalog_clubs", sa.column("competition_code", sa.String), sa.column("api_id", sa.Integer),
                 sa.column("name", sa.String), sa.column("tla", sa.String), sa.column("color", sa.String))


def _divisions() -> list[dict]:
    return sorted(json.loads(DATA.read_text(encoding="utf-8"))["divisions"], key=lambda d: (d["state"], d["level"]))


def upgrade() -> None:
    op.execute(f"UPDATE catalog_competitions SET sort_order = sort_order + {INTERNATIONAL_OFFSET} "
               "WHERE code NOT IN ('BSA', 'BSB', 'BSC')")
    divisions = _divisions()
    op.bulk_insert(competitions, [
        {"code": f"{d['state']}{d['level']}", "name": d["name"][:60], "season": d["season"], "sort_order": FIRST + i,
         "updated_at": None}
        for i, d in enumerate(divisions)
    ])
    op.bulk_insert(clubs, [
        {"competition_code": f"{d['state']}{d['level']}", "api_id": n, "name": c["name"][:40],
         "tla": c["tla"][:5].upper(), "color": c["color"]}
        for d in divisions for n, c in enumerate(d["clubs"], start=1)
    ])


def downgrade() -> None:
    codes = ", ".join(f"'{d['state']}{d['level']}'" for d in _divisions())
    op.execute(f"DELETE FROM catalog_competitions WHERE code IN ({codes})")
    op.execute(f"UPDATE catalog_competitions SET sort_order = sort_order - {INTERNATIONAL_OFFSET} "
               "WHERE code NOT IN ('BSA', 'BSB', 'BSC')")
