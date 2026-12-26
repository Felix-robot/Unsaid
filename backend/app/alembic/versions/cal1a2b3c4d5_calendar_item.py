"""calendar_item: lines someone put in their own calendar

Revision ID: cal1a2b3c4d5
Revises: bmp1a2b3c4d5
Create Date: 2026-12-26
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "cal1a2b3c4d5"
down_revision = "bmp1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "calendar_item",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(length=60), nullable=False),
        sa.Column("date", sqlmodel.sql.sqltypes.AutoString(length=10), nullable=False),
        sa.Column("s", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_calendar_item_owner_id", "calendar_item", ["owner_id"])


def downgrade() -> None:
    op.drop_table("calendar_item")
