"""「这次先不用」: a memory left out of the talks for a day. It is not deleted and comes back by itself."""

import uuid
from datetime import timedelta

from sqlalchemy import ColumnElement
from sqlmodel import Session, col, exists, or_, select

from app.agent.models import MemoryItem, utc_now
from app.bump.models import MemoryExclusion

FOR = timedelta(days=1)


def in_use(session_id: uuid.UUID | None = None) -> ColumnElement[bool]:
    """Anti-join for every read of memories that ends up in a talk."""

    return ~exists().where(
        col(MemoryExclusion.memory_id) == col(MemoryItem.id),
        col(MemoryExclusion.purpose_scope) == "CHAT",
        col(MemoryExclusion.expires_at) > utc_now(),
        or_(
            col(MemoryExclusion.session_id).is_(None),
            col(MemoryExclusion.session_id) == session_id,
        ),
    )


def set_aside(session: Session, memory_id: uuid.UUID, on: bool) -> None:
    for row in session.exec(
        select(MemoryExclusion).where(MemoryExclusion.memory_id == memory_id)
    ).all():
        session.delete(row)
    if on:
        session.add(MemoryExclusion(memory_id=memory_id, expires_at=utc_now() + FOR))
    session.commit()


def aside_ids(session: Session, owner_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        session.exec(
            select(MemoryItem.id).where(MemoryItem.owner_id == owner_id, ~in_use())
        ).all()
    )
