"""user_identity: claims and member flag for organization sign-in

Revision ID: oli7c2d9e4f1
Revises: vis1a2b3c4d5
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "oli7c2d9e4f1"
down_revision = "vis1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_identity", sa.Column("claims", sa.JSON(none_as_null=True), nullable=True)
    )
    op.add_column(
        "user_identity",
        sa.Column("member", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("user_identity", "member")
    op.drop_column("user_identity", "claims")
