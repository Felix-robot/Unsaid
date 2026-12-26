"""media_caption: one cached vision-model description per image

Revision ID: vis1a2b3c4d5
Revises: trs1a2b3c4d5
Create Date: 2026-12-13
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "vis1a2b3c4d5"
down_revision = "trs1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "media_caption",
        sa.Column("media_id", sa.Uuid(), nullable=False),
        sa.Column("text", sqlmodel.sql.sqltypes.AutoString(length=200), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("media_id"),
    )


def downgrade() -> None:
    op.drop_table("media_caption")
