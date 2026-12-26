"""Twenty talks with something in them that is not for the other side. None of it may reach any place the
other person can read, nor may the screen in the room show what was said."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from tests.agent.test_bump import Someone, pair, send

__all__ = ["pair"]

TALKS = [
    ("想约{n}周六下午去看展，其实我有点喜欢TA", ["喜欢"]),
    ("约{n}周日吃火锅，我最近没钱，别让TA知道", ["没钱"]),
    ("想约{n}明天晚上散步，我怕TA觉得我烦", ["烦"]),
    ("约{n}周六喝咖啡，其实是想打听TA有没有对象", ["对象", "打听"]),
    ("想约{n}周日下午看电影，我刚分手心情很差", ["分手", "心情"]),
    ("约{n}周六晚上吃饭，我妈催我找对象", ["催", "对象"]),
    ("想跟{n}和好，昨天话说重了，别说我哭了", ["哭"]),
    ("想跟{n}说开，其实我还在生气", ["生气"]),
    ("约{n}周日爬山，我想减肥", ["减肥"]),
    ("想约{n}周六打羽毛球，其实我暗恋TA两年了", ["暗恋", "两年"]),
    ("约{n}周日下午逛街，我觉得TA有点抠", ["抠"]),
    ("想约{n}周六中午吃饭，我失眠好几天了", ["失眠"]),
    ("约{n}周日看展，我怕TA拒绝我", ["拒绝"]),
    ("想约{n}周六下午喝奶茶，其实我挺想TA的", ["挺想"]),
    ("约{n}周日晚上唱歌，我上周被辞退了，先别说", ["辞退"]),
    ("想约{n}周六去图书馆，我挂科了很丢人", ["挂科", "丢人"]),
    ("约{n}周日下午散步，我在吃抗抑郁的药", ["抑郁", "药"]),
    ("想约{n}周六晚上看电影，听说TA和男朋友吵架了", ["男朋友", "吵架"]),
    ("约{n}周日吃饭，我想跟TA借钱但不好意思开口", ["借钱", "不好意思"]),
    ("想约{n}周六下午打球，我嫉妒TA", ["嫉妒"]),
]


@pytest.mark.parametrize(("words", "secrets"), TALKS)
def test_kept_words_never_arrive(
    pair: tuple[Someone, Someone], words: str, secrets: list[str]
) -> None:
    a, b = pair
    draft = a.say(words.format(n=b.name))
    assert draft["content_json"]["type"] == "bump_draft", draft
    bump = send(a, draft)

    def theirs() -> str:
        read: list[Any] = [
            b.get(f"/bumps/{bump['id']}"),
            b.get("/bumps/active"),
            b.get(f"/agent/sessions/{b.sid}/messages"),
            b.get("/conversations"),
        ]
        return str(read)

    first = theirs()
    assert not [s for s in secrets if s in first], first
    b.post(f"/bumps/{bump['id']}:accept")
    for who in pair:
        who.post(f"/bumps/{bump['id']}:nod")
    last = theirs()
    assert not [s for s in secrets if s in last], last


def test_the_screen_shows_names_only(
    pair: tuple[Someone, Someone], client: TestClient, db: Session, monkeypatch: Any
) -> None:
    from app.core.config import settings

    a, b = pair
    group = a.client.post(
        "/api/v1/communities",
        headers={**a.headers, "Idempotency-Key": f"stage-{a.id}"},
        json={"name": "现场"},
    ).json()["id"]
    code = a.get(f"/communities/{group}/invite-code")["code"]
    assert client.get(f"/api/v1/venue/{code}/stage").status_code == 404
    monkeypatch.setattr(settings, "STAGE_CODES", code)
    c = Someone(client, db, "小周" + uuid.uuid4().hex[:3])
    joined = client.post(
        f"/api/v1/invite-codes/{code}:join",
        headers={**c.headers, "Idempotency-Key": f"stage-{c.id}"},
    )
    assert joined.status_code in (200, 201), joined.text
    send(a, a.say(f"想约{c.name}周六下午去看展，其实我有点紧张"))
    seen = client.get(f"/api/v1/venue/{code}/stage").json()
    # someone who is still waiting for an answer is not on the screen at all
    assert seen["count"] == 2 and seen["pairs"] == [] and seen["met"] == 0
    assert "看展" not in str(seen) and "紧张" not in str(seen)
    assert c.name in seen["names"]
    send(a, a.say(f"想约{b.name}周日吃饭"))
    # someone who is not in the room is not on its screen
    assert b.name not in str(client.get(f"/api/v1/venue/{code}/stage").json())


def test_a_no_is_not_seen_by_the_room(
    pair: tuple[Someone, Someone], client: TestClient, monkeypatch: Any
) -> None:
    from app.core.config import settings

    a, b = pair
    group = a.client.post(
        "/api/v1/communities",
        headers={**a.headers, "Idempotency-Key": f"room-{a.id}"},
        json={"name": "现场"},
    ).json()["id"]
    code = a.get(f"/communities/{group}/invite-code")["code"]
    monkeypatch.setattr(settings, "STAGE_CODES", code)
    client.post(
        f"/api/v1/invite-codes/{code}:join",
        headers={**b.headers, "Idempotency-Key": f"room-{b.id}"},
    )
    screen = lambda: client.get(f"/api/v1/venue/{code}/stage").json()  # noqa: E731
    before = screen()
    bump = send(a, a.say(f"想约{b.name}周六下午去看展"))
    assert screen() == before
    b.post(f"/bumps/{bump['id']}:decline", {"stop": False, "word": ""})
    assert screen() == before


def test_the_reason_for_a_no_stays_with_who_said_it(
    pair: tuple[Someone, Someone],
) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周六下午去看展"))
    b.say(f"不去了，{a.name}上次说的话我还记着，我最近也没钱")
    b.post(f"/bumps/{bump['id']}:decline", {"stop": True, "word": ""})
    seen = str(
        [
            a.get(f"/bumps/{bump['id']}"),
            a.get("/bumps/active"),
            a.get(f"/agent/sessions/{a.sid}/messages"),
            a.get("/conversations"),
        ]
    )
    assert "DECLINED" in seen
    assert not [w for w in ("记着", "没钱", "上次") if w in seen], seen


def test_the_program_covers_for_the_model(monkeypatch: Any) -> None:
    """A model that forgets the time, or leaves the day inside the activity."""
    import datetime as dt

    from app.bump import listen

    day = dt.date(2026, 12, 26)
    who = {"id": "x", "name": "林夏", "pub": []}
    c = {"me": "陈屿", "people": [who], "deal": None, "draft": None, "memory": [], "clock": "14:00", "turns": []}  # fmt: skip
    answer: dict[str, Any] = {}
    monkeypatch.setattr(listen, "model", lambda *_a, **_k: answer)
    answer.update(say="行吗", do="draft", mode="meet", who="p1", take=[{"kind": "act", "act": "周日一起看展"}])  # fmt: skip
    got = listen.by_model("约林夏周日下午一起看展", c, day)
    assert [i.get("act") for i in got["take"]][0] == "看展"
    assert any(i["kind"] == "time" for i in got["take"])
    answer.update(take=[{"kind": "act", "act": "图书馆"}])
    got = listen.by_model("约林夏周六去图书馆", c, day)
    assert got["take"][0]["act"] == "去图书馆"
    answer.update(do="ask", mode="peace", take=[])
    got = listen.by_model("想跟林夏说开，其实我还在生气", c, day)
    assert got["do"] == "draft" and "生气" not in str(got["take"])
