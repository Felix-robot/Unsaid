"""日历: settled matters appear by themselves, one's own lines, clashes, and that it stays private."""

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.bump import calendar
from app.bump.service import now_cn
from tests.agent.test_bump import Someone, pair, send

__all__ = ["pair"]
MON = dt.date(2026, 12, 28)


def test_a_settled_matter_is_in_both_calendars(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周日下午去看展，其实有点紧张"))
    assert a.get("/calendar") == []
    b.post(f"/bumps/{bump['id']}:accept", {})
    a.post(f"/bumps/{bump['id']}:nod", {})
    done = b.post(f"/bumps/{bump['id']}:nod", {}).json()
    assert done["status"] == "AGREED"
    (mine,), (theirs,) = a.get("/calendar"), b.get("/calendar")
    assert mine["date"] == theirs["date"] == done["result"]["date"]
    assert b.name in mine["title"] and a.name in theirs["title"]
    assert "看展" in mine["title"] and "紧张" not in str(theirs)
    assert "看展" in a.say("看看我的日历")["content"]


def test_a_clash_is_told_to_its_owner_only(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    today = now_cn().date()
    sunday = today + dt.timedelta((6 - today.weekday()) or 7)
    made = b.post(
        "/calendar", {"title": "补牙", "date": sunday.isoformat(), "s": 15 * 60}
    )
    assert made.status_code == 200
    bump = send(a, a.say(f"想约{b.name}{'下' if today.weekday() == 6 else ''}周日下午去看展"))  # fmt: skip
    assert "补牙" in b.get(f"/bumps/{bump['id']}")["busy"]
    assert "补牙" not in str(a.get(f"/bumps/{bump['id']}"))
    path = f"/api/v1/calendar/{made.json()['id']}"
    assert a.client.delete(path, headers=a.headers).status_code == 404
    assert b.client.delete(path, headers=b.headers).status_code == 200
    assert b.get(f"/bumps/{bump['id']}")["busy"] is None


@pytest.mark.parametrize(
    ("text", "title", "date", "s"),
    [
        ("周三下午三点考试，记到日历", "考试", "2026-12-30", 900),
        ("帮我把明天晚上8点组会加进日历", "组会", "2026-12-29", 1200),
        ("记到日历：1月3号交房租", "交房租", "2027-01-03", None),
        ("请把后天有个面试放到我的日历里", "面试", "2026-12-30", None),
    ],
)
def test_told_in_the_chat(
    client: TestClient, db: Session, text: str, title: str, date: str, s: int | None
) -> None:
    a = Someone(client, db, "林一")
    got = calendar.command(db, a.id, text, MON)
    db.commit()
    assert got and "记到日历了" in got[0], got
    (item,) = calendar.listing(db, a.id, MON)
    assert (item["title"], item["date"], item["s"]) == (title, date, s)


@pytest.mark.parametrize(
    "text",
    ["写一个日历小程序的需求文档", "日历怎么做数据库设计", "我今天有什么可以改进的", "这周有什么比赛", "推荐个日历软件"],
)  # fmt: skip
def test_other_talk_is_left_alone(client: TestClient, db: Session, text: str) -> None:
    a = Someone(client, db, "林一")
    assert calendar.command(db, a.id, text, MON) is None


def test_no_day_asks(client: TestClient, db: Session) -> None:
    a = Someone(client, db, "林一")
    got: Any = calendar.command(db, a.id, "把考试记到日历", MON)
    assert "哪一天" in got[0]
