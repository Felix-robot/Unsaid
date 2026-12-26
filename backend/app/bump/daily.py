"""One small question every few days (日常小问题). An answer is an ordinary memory of its owner: 「把关于看展的
记忆删掉」 removes it everywhere. It stays with the owner unless they let people they know see it; only then can a
friend's Tiro use it as a reason to ask (「TA 最近想看展」)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, AgentSession, MemoryItem, utc_now

TYPE = "daily_ask"
SOURCE = "DAILY"
KNOWN = "KNOWN"  # people who could ask me through my Tiro (service.known_ids)
GAP, QUIET = timedelta(days=3), timedelta(days=14)
FRESH = timedelta(days=45)

# id, question, options, how the answer reads, whether it goes stale
QUESTIONS: tuple[tuple[str, str, tuple[str, ...], str, bool], ...] = (
    ("watch", "最近有什么想看的？", ("展", "电影", "演出", "比赛"), "最近想看{}", True),
    ("weekend", "周末更想怎么过？", ("躺着", "出门走走", "约朋友", "学点东西"), "周末喜欢{}", False),
    ("eat", "最近想吃什么？", ("火锅", "烧烤", "日料", "甜品"), "最近想吃{}", True),
    ("when", "什么时候约你，你最容易答应？", ("工作日晚上", "周六下午", "周日下午", "临时起意"), "{}最好约", False),
    ("mbti", "你的 MBTI 是什么？", ("I 人", "E 人", "没测过"), "{}", False),
)  # fmt: skip
BY_ID = {q[0]: q for q in QUESTIONS}


def shared(session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """What these people let others see. Callers pass only people the viewer
    may ask (known_ids)."""

    out: dict[uuid.UUID, list[str]] = defaultdict(list)
    if not ids:
        return out
    now = utc_now()
    rows = session.exec(
        select(MemoryItem)
        .where(
            col(MemoryItem.owner_id).in_(ids),
            MemoryItem.source_type == SOURCE,
            MemoryItem.visibility_scope == KNOWN,
            MemoryItem.confirmation_status == "CONFIRMED",
            col(MemoryItem.revoked_at).is_(None),
        )
        .order_by(col(MemoryItem.created_at).desc())
    ).all()
    for row in rows:
        if row.valid_until and _aware(row.valid_until) <= now:
            continue
        if len(out[row.owner_id]) < 4:
            out[row.owner_id].append(str(row.content.get("text") or "")[:40])
    return out


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def keep(
    session: Session, owner_id: uuid.UUID, qid: str, text: str, share: bool, stale: bool
) -> MemoryItem:
    """The newest answer to a question replaces the one before."""

    for old in session.exec(
        select(MemoryItem).where(
            MemoryItem.owner_id == owner_id,
            MemoryItem.source_type == SOURCE,
            col(MemoryItem.revoked_at).is_(None),
        )
    ).all():
        if old.content.get("daily") == qid:
            old.revoked_at = utc_now()
            session.add(old)
    item = MemoryItem(
        owner_id=owner_id,
        memory_type="SEMANTIC",
        content={"text": text, "daily": qid},
        source_type=SOURCE,
        visibility_scope=KNOWN if share else "PRIVATE",
        valid_until=utc_now() + FRESH if stale else None,
    )
    session.add(item)
    session.flush()
    return item


def _asked(session: Session, owner_id: uuid.UUID) -> list[AgentMessage]:
    rows = session.exec(
        select(AgentMessage)
        .join(AgentSession, col(AgentSession.id) == col(AgentMessage.session_id))
        .where(
            AgentSession.owner_id == owner_id,
            AgentMessage.role == "assistant",
            col(AgentMessage.run_id).is_(None),
        )
        .order_by(col(AgentMessage.created_at).desc())
        .limit(60)
    ).all()
    return [m for m in rows if (m.content_json or {}).get("type") == TYPE]


def next_question(session: Session, owner_id: uuid.UUID) -> dict[str, Any] | None:
    """The card to post now, or None. Two passes in a row: leave them alone for two weeks."""

    before = _asked(session, owner_id)
    if before:
        passed = [not (m.content_json or {}).get("text") for m in before[:2]]
        wait = QUIET if len(passed) == 2 and all(passed) else GAP
        if _aware(before[0].created_at) > utc_now() - wait:
            return None
    done = {(m.content_json or {}).get("qid") for m in before}
    for qid, title, options, _, _ in QUESTIONS:
        if qid not in done:
            return {"type": TYPE, "qid": qid, "title": title, "options": list(options)}
    return None


def answer(
    session: Session,
    *,
    owner_id: uuid.UUID,
    message_id: uuid.UUID,
    text: str,
    share: bool,
) -> dict[str, Any]:
    """Empty text = passed. Answering again changes the answer or who sees it."""

    message = session.get(AgentMessage, message_id)
    chat = session.get(AgentSession, message.session_id) if message else None
    cj = dict((message.content_json or {}) if message else {})
    if (
        message is None
        or chat is None
        or chat.owner_id != owner_id
        or cj.get("type") != TYPE
    ):
        raise LookupError
    _, _, _, pattern, stale = BY_ID[cj["qid"]]
    said = " ".join(text.split())[:16]
    if said and said != "没测过":
        line = pattern.format(said)
        keep(session, owner_id, cj["qid"], line, share, stale)
        cj.update(text=line, pick=said, share=share, passed=False)
    else:
        cj.update(text="", passed=True)
    message.content_json = cj
    session.add(message)
    session.commit()
    return cj
