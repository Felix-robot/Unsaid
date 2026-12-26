"""A thing on one's planet is one feeling over a stretch of days. Opened, it is a talk of its own: the sentences that
made it, then whatever is said next. The main talk keeps its copy; nothing is moved."""

import uuid
from datetime import timedelta

from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, AgentSession, utc_now
from app.bump import service as S

NAMES = {"flower": "高兴的事", "stone": "说不出口的话", "kettle": "生气的事", "kite": "想着的事"}
# quiet for longer than this: the next time is a new stretch, and a new talk
STRETCH = timedelta(days=7)


def open_talk(
    session: Session, *, user_id: uuid.UUID, thing: str, about: list[uuid.UUID]
) -> AgentSession:
    title = S.THING + NAMES[thing]
    chat = session.exec(
        select(AgentSession)
        .where(
            AgentSession.owner_id == user_id, AgentSession.status == "ACTIVE",
            AgentSession.title == title,
            col(AgentSession.last_active_at) > utc_now() - STRETCH,
        )
        .order_by(col(AgentSession.last_active_at).desc())
    ).first()  # fmt: skip
    if chat is None:
        chat = AgentSession(owner_id=user_id, title=title)
        session.add(chat)
        session.flush()
    session.refresh(chat, with_for_update=True)
    here = {
        (m.content_json or {}).get("from")
        for m in session.exec(
            select(AgentMessage).where(AgentMessage.session_id == chat.id)
        ).all()
    }
    rows = session.exec(
        select(AgentMessage)
        .join(AgentSession, col(AgentSession.id) == col(AgentMessage.session_id))
        .where(
            AgentSession.owner_id == user_id,
            col(AgentMessage.id).in_(about),
            AgentMessage.role == "assistant",
            AgentMessage.session_id != chat.id,
        )
        .order_by(col(AgentMessage.created_at), col(AgentMessage.seq))
    ).all()
    for reply in rows:
        said = session.exec(
            select(AgentMessage)
            .where(
                AgentMessage.session_id == reply.session_id,
                AgentMessage.role == "user",
                AgentMessage.seq < reply.seq,
            )
            .order_by(col(AgentMessage.seq).desc())
            .limit(1)
        ).first()
        for m in (said, reply):
            if m is None or str(m.id) in here:
                continue
            here.add(str(m.id))
            chat.last_message_seq += 1
            # the words only: a card stays where it can be answered
            session.add(AgentMessage(
                session_id=chat.id, seq=chat.last_message_seq, role=m.role, content=m.content,
                content_json={"from": str(m.id)}, created_at=m.created_at,
            ))  # fmt: skip
    chat.last_active_at = utc_now()
    session.add(chat)
    session.commit()
    session.refresh(chat)
    return chat
