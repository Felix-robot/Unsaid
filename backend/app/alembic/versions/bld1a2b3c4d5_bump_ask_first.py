"""agent_bump: ask about the matter first, say who later

Revision ID: bld1a2b3c4d5
Revises: cal1a2b3c4d5
Create Date: 2026-12-26
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "bld1a2b3c4d5"
down_revision = "cal1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_bump",
        sa.Column(
            "ask",
            sqlmodel.sql.sqltypes.AutoString(length=200),
            nullable=False,
            server_default="",
        ),
    )
    op.add_column(
        "agent_bump",
        sa.Column("known", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("agent_bump", "known")
    op.drop_column("agent_bump", "ask")
