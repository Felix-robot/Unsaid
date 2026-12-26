"""The small question every few days: private unless its owner says otherwise."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from app.agent.models import AgentMessage, utc_now
from tests.agent.test_bump import Someone, pair

__all__ = ["pair"]


def _hour_ago(who: Someone) -> None:
    """Nobody has said a word for an hour; a small question keeps its own date."""

    who.db.expire_all()
    for row in who.db.exec(select(AgentMessage).where(AgentMessage.session_id == uuid.UUID(who.sid))).all():  # fmt: skip
        if (row.content_json or {}).get("type") != "daily_ask":
            row.created_at = min(_utc(row.created_at), utc_now() - timedelta(hours=1))
            who.db.add(row)
    who.db.commit()


def _utc(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def ask(who: Someone) -> dict[str, Any] | None:
    _hour_ago(who)
    who.post("/agent/profile-quiz:ensure", {"session_id": who.sid})
    said = who.get(f"/agent/sessions/{who.sid}/messages")
    last = said[-1] if said else {"content_json": {}}
    return last if last["content_json"].get("type") == "daily_ask" else None


def hint(who: Someone, name: str) -> str:
    draft = who.say(f"想约{name}")
    who.post(f"/bumps/drafts/{draft['id']}:cancel")
    return str(draft["content"])


def age(db: Session, message_id: str, days: int) -> None:
    row = db.get(AgentMessage, uuid.UUID(message_id))
    assert row
    row.created_at = utc_now() - timedelta(days=days)
    db.add(row)
    db.commit()


def test_a_shared_answer_is_a_reason_to_ask(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    b.follow(a)  # 「认识的人」 are those b chose too
    b.say("你好")
    card = ask(b)
    assert card and card["content_json"]["qid"] == "watch"
    assert ask(b) and b.last()["id"] == card["id"]  # not a second one
    path = f"/bumps/daily/{card['id']}"
    assert a.post(path, {"text": "展", "share": True}).status_code == 404
    assert b.post(path, {"text": "展"}).json()["share"] is False
    assert "展" not in hint(a, b.name)
    b.post(path, {"text": "展", "share": True})
    assert "最近想看展" in hint(a, b.name)
    a.say(f"想约{b.name}")
    card = a.say("行，那就看展")["content_json"]
    assert [i["kind"] for i in card["take"]] == ["want", "act"], card
    # an ordinary memory of b's: b's words delete it for everyone
    assert "最近想看展" in b.say("你现在记住了我什么？")["content"]
    assert "删掉了 1 条" in b.say("把关于看展的记忆删掉")["content"]
    assert "展" not in hint(a, b.name)


def test_passing_twice_buys_two_quiet_weeks(
    pair: tuple[Someone, Someone], db: Session
) -> None:
    a, _ = pair
    assert ask(a) is None  # the first words are the owner's
    a.say("你好")
    first = ask(a)
    assert first
    a.post(f"/bumps/daily/{first['id']}", {"text": ""})
    age(db, first["id"], 30)
    second = ask(a)
    assert second and second["id"] != first["id"]
    a.post(f"/bumps/daily/{second['id']}", {"text": ""})
    age(db, second["id"], 4)
    again = ask(a)
    assert again and again["id"] == second["id"]
    age(db, second["id"], 15)
    third = ask(a)
    assert third and third["id"] != second["id"]


def test_not_while_they_are_talking(pair: tuple[Someone, Someone]) -> None:
    a, _ = pair
    a.say("你好")
    said = a.last()["id"]
    a.post("/agent/profile-quiz:ensure", {"session_id": a.sid})
    assert a.last()["id"] == said
    assert ask(a)
