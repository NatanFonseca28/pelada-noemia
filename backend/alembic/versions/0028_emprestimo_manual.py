"""empréstimo escolhido na súmula (quem completa o time numa partida ainda não encerrada)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-09
"""
import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("match_loans", sa.Column("manual", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.execute("DELETE FROM match_loans WHERE manual")
    op.drop_column("match_loans", "manual")
