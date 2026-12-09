"""clubes do Brasileirão Série B e Série C 2026 (cadastro próprio, escudo gerado pelo app)

O plano grátis do football-data.org só tem a Série A; estes campeonatos não são sincronizados.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-09
"""
import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

# (nome exibido, sigla, cor principal)
SERIE_B = [
    ("América-MG", "AME", "#1f9d55"), ("Athletic-MG", "ATH", "#1f2937"), ("Atlético-GO", "ACG", "#c8102e"),
    ("Avaí", "AVA", "#2f6fdb"), ("Botafogo-SP", "BSP", "#c8102e"), ("Ceará", "CEA", "#1f2937"),
    ("CRB", "CRB", "#d71920"), ("Criciúma", "CRI", "#f4c20d"), ("Cuiabá", "CUI", "#0e7a3e"),
    ("Fortaleza", "FOR", "#1f4fa3"), ("Goiás", "GOI", "#1f7a3a"), ("Juventude", "JUV", "#1f9d55"),
    ("Londrina", "LON", "#56b4e9"), ("Náutico", "NAU", "#c8102e"), ("Novorizontino", "NOV", "#f4c20d"),
    ("Operário-PR", "OPE", "#1f2937"), ("Ponte Preta", "PON", "#1f2937"), ("São Bernardo", "SBE", "#f4c20d"),
    ("Sport", "SPT", "#c8102e"), ("Vila Nova", "VIL", "#c8102e"),
]
SERIE_C = [
    ("Amazonas", "AMZ", "#f4c20d"), ("Anápolis", "ANA", "#c8102e"), ("Barra", "BFC", "#1d4ed8"),
    ("Botafogo-PB", "BPB", "#1f2937"), ("Brusque", "BRU", "#f4c20d"), ("Caxias", "CAX", "#7a1f2b"),
    ("Confiança", "CON", "#1d4ed8"), ("Ferroviária", "FER", "#7a1f2b"), ("Figueirense", "FIG", "#1f2937"),
    ("Floresta", "FLO", "#1f9d55"), ("Guarani", "GUA", "#1f9d55"), ("Inter de Limeira", "INL", "#1f2937"),
    ("Itabaiana", "ITB", "#1d4ed8"), ("Ituano", "ITU", "#c8102e"), ("Maranhão", "MAC", "#1d4ed8"),
    ("Maringá", "MRG", "#2f6fdb"), ("Paysandu", "PAY", "#56b4e9"), ("Santa Cruz", "STC", "#c8102e"),
    ("Volta Redonda", "VOL", "#f4c20d"), ("Ypiranga", "YPI", "#f4c20d"),
]
LOCAL = {"BSB": ("Brasileirão Série B", 1, SERIE_B), "BSC": ("Brasileirão Série C", 2, SERIE_C)}

competitions = sa.table("catalog_competitions", sa.column("code", sa.String), sa.column("name", sa.String),
                        sa.column("season", sa.SmallInteger), sa.column("sort_order", sa.SmallInteger),
                        sa.column("updated_at", sa.DateTime(timezone=True)))
clubs = sa.table("catalog_clubs", sa.column("competition_code", sa.String), sa.column("api_id", sa.Integer),
                 sa.column("name", sa.String), sa.column("tla", sa.String), sa.column("color", sa.String))


def upgrade() -> None:
    # Série B e C logo depois da Série A no seletor: os demais campeonatos descem duas posições
    op.execute("UPDATE catalog_competitions SET sort_order = sort_order + 2 WHERE code <> 'BSA'")
    op.bulk_insert(competitions, [
        {"code": code, "name": name, "season": 2026, "sort_order": order, "updated_at": None}
        for code, (name, order, _) in LOCAL.items()
    ])
    op.bulk_insert(clubs, [
        {"competition_code": code, "api_id": i, "name": name, "tla": tla, "color": color}
        for code, (_, _, rows) in LOCAL.items() for i, (name, tla, color) in enumerate(rows, start=1)
    ])


def downgrade() -> None:
    op.execute("DELETE FROM catalog_competitions WHERE code IN ('BSB', 'BSC')")  # clubes saem em cascata
    op.execute("UPDATE catalog_competitions SET sort_order = sort_order - 2 WHERE code <> 'BSA'")
