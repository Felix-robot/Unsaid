"""agent_bump: one matter two people's Tiros carry between them

Revision ID: bmp1a2b3c4d5
Revises: oli7c2d9e4f1
Create Date: 2026-12-26
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "bmp1a2b3c4d5"
down_revision = "oli7c2d9e4f1"
branch_labels = None
depends_on = None


def _text(size: int) -> sa.types.TypeEngine:
    return sqlmodel.sql.sqltypes.AutoString(length=size)


def upgrade() -> None:
    op.create_table(
        "agent_bump",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("sender_id", sa.Uuid(), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), nullable=False),
        sa.Column("mode", _text(16), nullable=False),
        sa.Column("status", _text(16), nullable=False),
        sa.Column("line", _text(200), nullable=False),
        sa.Column("word", _text(60), nullable=False),
        sa.Column("reply_word", _text(60), nullable=False),
        sa.Column("sender_items", sa.JSON(), nullable=False),
        sa.Column("recipient_items", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("sender_nod", sa.Boolean(), nullable=False),
        sa.Column("recipient_nod", sa.Boolean(), nullable=False),
        sa.Column("stopped", sa.Boolean(), nullable=False),
        sa.Column("rounds", sa.Integer(), nullable=False),
        sa.Column("asked_again", sa.Boolean(), nullable=False),
        sa.Column("sender_again", sa.Boolean(), nullable=True),
        sa.Column("recipient_again", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["sender_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["recipient_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for name in ("sender_id", "recipient_id", "status", "stopped"):
        op.create_index(f"ix_agent_bump_{name}", "agent_bump", [name])


def downgrade() -> None:
    op.drop_table("agent_bump")
