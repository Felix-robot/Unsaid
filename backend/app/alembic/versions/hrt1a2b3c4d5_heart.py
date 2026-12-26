"""碰心意 and 偶尔问问: wishes, rounds, cards, consent, audit; memory_exclusions; room_stage

Revision ID: hrt1a2b3c4d5
Revises: bld1a2b3c4d5
Create Date: 2026-12-26
"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "hrt1a2b3c4d5"
down_revision = "bld1a2b3c4d5"
branch_labels = None
depends_on = None


def _c(name: str, kind: object, null: bool = False) -> sa.Column:
    return sa.Column(name, kind, nullable=null)


def _s(size: int) -> object:
    return sqlmodel.sql.sqltypes.AutoString(length=size)


U, D, B = sa.Uuid(), sa.DateTime(), sa.Boolean()
# table -> columns, primary key, foreign keys, indexed columns
TABLES = {
    "heart_wish": (
        [_c("id", U), _c("community_id", U), _c("owner_id", U), _c("target_id", U), _c("kind", _s(16)),
         _c("status", _s(16)), _c("created_at", D), _c("expires_at", D)],
        ["id"], {"community_id": "community.id", "owner_id": "user.id", "target_id": "user.id"},
        ["community_id", "owner_id", "target_id"],
    ),
    "heart_round": (
        [_c("id", U), _c("community_id", U), _c("opened_at", D), _c("closes_at", D), _c("released_at", D, True)],
        ["id"], {"community_id": "community.id"}, ["community_id"],
    ),
    "heart_ask": (
        [_c("id", U), _c("round_id", U), _c("owner_id", U), _c("about_id", U, True), _c("status", _s(16)),
         _c("message_id", U, True), _c("created_at", D)],
        ["id"], {"round_id": "heart_round.id", "owner_id": "user.id", "about_id": "user.id"},
        ["round_id", "owner_id", "about_id"],
    ),
    "heart_consent": (
        [_c("community_id", U), _c("owner_id", U), _c("agreed", B, True), _c("updated_at", D)],
        ["community_id", "owner_id"], {"community_id": "community.id", "owner_id": "user.id"}, [],
    ),
    "heart_audit": (
        [_c("id", U), _c("actor_id", U), _c("action", _s(16)), _c("pair", _s(32)), _c("created_at", D)],
        ["id"], {}, ["actor_id", "pair"],
    ),
    "memory_exclusions": (
        [_c("id", U), _c("memory_id", U), _c("session_id", U, True), _c("purpose_scope", _s(16)), _c("expires_at", D)],
        ["id"], {"memory_id": "memory_item.id"}, ["memory_id"],
    ),
    "room_stage": (
        [_c("community_id", U), _c("phase", _s(16)), _c("next_at", D, True)],
        ["community_id"], {"community_id": "community.id"}, [],
    ),
}  # fmt: skip


def upgrade() -> None:
    for name, (columns, key, foreign, indexed) in TABLES.items():
        op.create_table(
            name,
            *columns,
            sa.PrimaryKeyConstraint(*key),
            *(sa.ForeignKeyConstraint([a], [b]) for a, b in foreign.items()),
        )
        for column in indexed:
            op.create_index(f"ix_{name}_{column}", name, [column])


def downgrade() -> None:
    for name in reversed(TABLES):
        op.drop_table(name)
