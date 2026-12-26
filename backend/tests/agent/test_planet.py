"""星球上的东西：自己的每件单独一个对话；别人的菜篮子和 Tiro 只有公开资料。"""

import json
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agent.models import AgentMessage
from app.bump import listen
from app.content.profiles import PublicProfile
from tests.agent.test_sky import Sky

SECRET = "其实我偷偷喜欢小满"


@pytest.fixture
def two(client: TestClient, db: Session) -> tuple[Sky, Sky]:
    a = Sky(client, db, "林一" + uuid.uuid4().hex[:3])
    b = Sky(client, db, "周然" + uuid.uuid4().hex[:3])
    a.follow(b)
    return a, b


def _open(a: Sky, thing: str, about: list[str]) -> dict[str, Any]:
    done = a.post("/agent/sessions", {"thing": thing, "about": about})
    assert done.status_code == 201, done.text
    return done.json()


def _said(a: Sky, sid: str) -> list[tuple[str, str]]:
    return [(m["role"], m["content"]) for m in a.get(f"/agent/sessions/{sid}/messages")]


def test_a_thing_is_its_own_talk(two: tuple[Sky, Sky], db: Session) -> None:
    a, b = two
    a.say(f"跟{b.name}吵架了，气死了")
    lamp = a.sky()["lamps"][0]
    main = _said(a, a.sid)
    chat = _open(a, "kettle", [lamp["m"]])
    assert chat["id"] != str(a.sid)
    assert _said(a, chat["id"]) == main[-2:]
    # opened again: the same talk, nothing twice; and the main one is untouched
    again = _open(a, "kettle", [lamp["m"]])
    assert again["id"] == chat["id"] and len(_said(a, chat["id"])) == 2
    assert _said(a, a.sid) == main
    assert len(a.sky()["lamps"]) == 1
    # another feeling is another talk
    assert _open(a, "kite", [])["id"] != chat["id"]


def test_nobody_opens_a_talk_with_my_words(two: tuple[Sky, Sky]) -> None:
    a, b = two
    a.say(f"跟{b.name}吵架了，气死了")
    lamp = a.sky()["lamps"][0]
    assert _said(b, _open(b, "kettle", [lamp["m"]])["id"]) == []


def test_what_arrives_goes_to_the_main_talk(two: tuple[Sky, Sky], db: Session) -> None:
    from app.bump.service import tiro_session

    a, _ = two
    a.say("今天好累")
    _open(a, "stone", [])
    assert str(tiro_session(db, uuid.UUID(str(a.id))).id) == str(a.sid)


def test_their_tiro_knows_only_their_page(
    two: tuple[Sky, Sky], db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = two
    b.say(SECRET)
    db.add(PublicProfile(
        user_id=b.id, handle="p" + uuid.uuid4().hex[:8], display_name=b.name, headline="做前端",
        bio="写过两个小程序", visibility="PUBLIC", recommend_visible=True, search_visible=True,
    ))  # fmt: skip
    db.commit()
    shown = a.get(f"/sky/people/{b.id}")
    assert shown["headline"] == "做前端" and SECRET not in json.dumps(shown, ensure_ascii=False)
    seen: list[str] = []

    def model(system: str, user: str, **_: Any) -> str:
        seen.append(system + user)
        return "他做前端，写过两个小程序。"

    monkeypatch.setattr(listen, "model", model)
    got = a.ok(f"/sky/people/{b.id}/tiro", {"turns": [{"who": "me", "text": "他喜欢谁？"}]})
    assert got["say"] == "他做前端，写过两个小程序。"
    assert "做前端" in seen[0] and "偷偷喜欢" not in seen[0]
    # it reaches nobody: nothing new on their side
    assert not any("他喜欢谁" in m.content for m in db.exec(select(AgentMessage)).all())


def test_a_hidden_page_shows_nothing(two: tuple[Sky, Sky], db: Session) -> None:
    a, b = two
    db.add(PublicProfile(
        user_id=b.id, handle="p" + uuid.uuid4().hex[:8], display_name=b.name, headline="做前端",
        bio="写过两个小程序", visibility="PRIVATE",
    ))  # fmt: skip
    db.commit()
    assert a.get(f"/sky/people/{b.id}")["headline"] == ""


def test_a_stranger_has_no_way_in(two: tuple[Sky, Sky], client: TestClient, db: Session) -> None:
    a, _ = two
    c = Sky(client, db, "陌生" + uuid.uuid4().hex[:3])
    done = a.post(f"/sky/people/{c.id}/tiro", {"turns": [{"who": "me", "text": "在吗"}]})
    assert done.status_code == 404


def test_said_at_the_kettle_then_asked_in_the_main_talk(
    two: tuple[Sky, Sky], client: TestClient, db: Session
) -> None:
    from app.bump import sky

    a, b = two
    c = Sky(client, db, "阿青" + uuid.uuid4().hex[:3])
    a.follow(c)
    main = a.sid
    a.sid = _open(a, "kettle", [])["id"]
    a.say(f"{b.name}总把我的杯子拿走，气死了")
    a.say(f"{c.name}昨天又迟到，烦死了")
    a.sid = main
    me = uuid.UUID(str(a.id))
    got = sky._from_things(db, me, {"id": str(b.id), "name": b.name}, [])
    assert [m.content for m in got] == [f"{b.name}总把我的杯子拿走，气死了"]
    # and only mine
    assert sky._from_things(db, uuid.UUID(str(b.id)), {"id": str(a.id), "name": a.name}, []) == []
