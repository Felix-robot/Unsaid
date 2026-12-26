"""trust levels: tag endorsements, work links, school mail verification

Revision ID: trs1a2b3c4d5
Revises: skl1a2b3c4d5
Create Date: 2026-12-13
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "trs1a2b3c4d5"
down_revision = "skl1a2b3c4d5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tag_endorsement",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("normalized_tag", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("endorser_id", sa.Uuid(), nullable=False),
        sa.Column("note", sqlmodel.sql.sqltypes.AutoString(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("hidden_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"]),
        sa.ForeignKeyConstraint(["endorser_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "normalized_tag", "endorser_id"),
    )
    op.create_index("ix_tag_endorsement_owner_id", "tag_endorsement", ["owner_id"])
    op.create_index("ix_tag_endorsement_endorser_created", "tag_endorsement", ["endorser_id", "created_at"])
    op.create_table(
        "tag_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("normalized_tag", sqlmodel.sql.sqltypes.AutoString(length=40), nullable=False),
        sa.Column("url", sqlmodel.sql.sqltypes.AutoString(length=300), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "normalized_tag"),
    )
    op.create_index("ix_tag_evidence_user_id", "tag_evidence", ["user_id"])
    op.create_table(
        "school_verification",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("domain", sqlmodel.sql.sqltypes.AutoString(length=120), nullable=False),
        sa.Column("verified_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("school_verification")
    op.drop_index("ix_tag_evidence_user_id", table_name="tag_evidence")
    op.drop_table("tag_evidence")
    op.drop_index("ix_tag_endorsement_endorser_created", table_name="tag_endorsement")
    op.drop_index("ix_tag_endorsement_owner_id", table_name="tag_endorsement")
    op.drop_table("tag_endorsement")
