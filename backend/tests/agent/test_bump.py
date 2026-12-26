"""Tiro to Tiro: the whole way in the usual chat, two accounts."""

import uuid
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, AgentSession, MemoryItem, UserBlock, utc_now
from app.bump.models import AgentBump
from app.content.models import Follow
from app.models import User
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

API = "/api/v1"
# always two days ahead: a fixed weekday runs out of afternoon once a week
DAY = "周" + "一二三四五六日"[(datetime.now(ZoneInfo("Asia/Shanghai")).weekday() + 2) % 7]  # fmt: skip


class Someone:
    def __init__(self, client: TestClient, db: Session, name: str) -> None:
        self.client, self.db, self.name = client, db, name
        email = random_email()
        self.headers = authentication_token_from_email(
            client=client, email=email, db=db
        )
        user = db.exec(select(User).where(User.email == email)).one()
        user.full_name = name
        db.add(user)
        db.commit()
        self.id = user.id
        self.sid = self.post("/agent/sessions", {}).json()["id"]

    def post(self, path: str, body: Any = None) -> Any:
        return self.client.post(f"{API}{path}", headers=self.headers, json=body)

    def get(self, path: str) -> Any:
        return self.client.get(f"{API}{path}", headers=self.headers).json()

    def say(self, text: str) -> dict[str, Any]:
        done = self.post(
            f"/agent/sessions/{self.sid}/runs",
            {
                "message": {
                    "client_message_id": str(uuid.uuid4()),
                    "content": text,
                },
                # the app sends this with every message
                "client_context": {"match_after_publish": True},
            },
        )
        assert done.status_code == 202, done.text
        return self.last()

    def last(self) -> dict[str, Any]:
        return self.get(f"/agent/sessions/{self.sid}/messages")[-1]

    def follow(self, other: Someone) -> None:
        self.db.add(Follow(follower_id=self.id, followee_id=other.id))
        self.db.commit()


@pytest.fixture
def pair(client: TestClient, db: Session) -> tuple[Someone, Someone]:
    a = Someone(client, db, "林一" + uuid.uuid4().hex[:3])
    b = Someone(client, db, "周然" + uuid.uuid4().hex[:3])
    a.follow(b)
    return a, b


def send(who: Someone, message: dict[str, Any], **body: Any) -> dict[str, Any]:
    done = who.post(
        f"/bumps/drafts/{message['id']}:send", {"drop": [], "carry": [], **body}
    )
    assert done.status_code == 200, done.text
    return done.json()


def test_meet_from_chat_to_direct_messages(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    draft = a.say(f"想约{b.name}{DAY}下午去看展，其实我有点想她，别说")
    card = draft["content_json"]
    assert card["type"] == "bump_draft", draft
    assert card["who"] == str(b.id)
    assert {"act", "time"} <= {i["kind"] for i in card["take"]}
    # nothing has reached the other person before the owner confirmed
    assert b.get("/bumps/active")["waiting"] == 0
    seen = send(a, draft)
    assert seen["status"] == "INVITED"
    assert a.last()["content_json"]["type"] == "bump"
    assert b.get("/bumps/active")["waiting"] == 1
    got = b.last()
    assert got["content_json"] == {"type": "bump", "bump_id": seen["id"]}
    theirs = b.get(f"/bumps/{seen['id']}")
    assert "看展" in theirs["line"]
    assert "想她" not in str(theirs) and theirs["items"] == []
    # the same draft cannot be sent twice
    assert a.post(f"/bumps/drafts/{draft['id']}:send", {}).status_code == 409
    # the recipient answers in words, in their own chat
    reply = b.say(f"可以啊，{DAY}三点以后行，别太晚")
    assert reply["content_json"]["type"] == "bump_draft", reply
    assert reply["content_json"]["bump_id"] == seen["id"]
    slip = send(b, reply)
    assert slip["status"] == "SLIP", slip
    assert DAY in slip["result"]["line"] or "看展" in slip["result"]["line"]
    assert a.get("/bumps/active")["waiting"] == 1
    one = a.post(f"/bumps/{seen['id']}:nod").json()
    assert one["status"] == "SLIP" and one["nod"] == {"me": True, "peer": False}
    two = b.post(f"/bumps/{seen['id']}:nod").json()
    assert two["status"] == "AGREED"
    assert two["chat"]["conversation_id"]
    assert a.get(f"/bumps/{seen['id']}")["chat"] == two["chat"]


def test_keep_goes_only_when_chosen(pair: tuple[Someone, Someone], db: Session) -> None:
    a, b = pair
    draft = a.say(f"想约{b.name}周日吃饭")
    row = db.get(AgentMessage, uuid.UUID(draft["id"]))
    assert row
    row.content_json = {
        **row.content_json,
        "keep": [
            {"kind": "note", "text": "上次没说完"},
            {"kind": "note", "text": "其实很紧张"},
        ],
    }
    db.add(row)
    db.commit()
    bump = send(a, draft, carry=[0])
    theirs = b.get(f"/bumps/{bump['id']}")
    assert theirs["word"] == ""  # never the asker's own words
    assert "紧张" not in str(theirs)


def test_recruit_ask_the_first_one(pair: tuple[Someone, Someone], db: Session) -> None:
    """招人: search, then 「帮我问问第一个」 carries the need to that person."""
    a, b = pair
    chat = db.get(AgentSession, uuid.UUID(a.sid))
    assert chat
    chat.last_message_seq += 1
    db.add(AgentMessage(session_id=chat.id, seq=chat.last_message_seq, role="assistant", content="找到 1 位", content_json={"type": "people_search", "query": "找个会前端的一起做校园二手小程序", "candidates": [{"user_id": str(b.id), "name": b.name, "reasons": []}]}))  # fmt: skip
    db.add(chat)
    db.commit()
    draft = a.say("帮我问问第一个")
    card = draft["content_json"]
    assert card["type"] == "bump_draft" and card["mode"] == "team", draft
    bump = send(a, draft)
    assert b.name not in b.get(f"/bumps/{bump['id']}")["line"]
    done = b.post(f"/bumps/{bump['id']}:accept").json()
    assert done["status"] == "SLIP", done
    # a button on the person's card does the same
    c = Someone(a.client, db, "陈可" + uuid.uuid4().hex[:3])
    a.follow(c)
    made = a.post("/bumps/drafts", {"user_id": str(c.id), "text": "找个会前端的一起做校园二手小程序", "session_id": a.sid})  # fmt: skip
    assert made.status_code == 200, made.text
    assert a.last()["content_json"]["who"] == str(c.id)


def test_recruit_words_without_a_model() -> None:
    from datetime import date

    from app.bump.listen import invite
    from app.bump.rules import clean, team_need

    day = date(2026, 12, 26)
    got = team_need("帮我找个会前端的一起做校园二手小程序", day)
    assert [i["text"] for i in got] == ["想做校园二手小程序", "缺一个会前端的人"]
    line = invite("林一", "team", [clean({"kind": "want"}, day), *got], day)
    assert "林一想做校园二手小程序" in line and "缺一个会前端的人" in line
    assert "帮我" not in line


def test_agreed_slip_opens_the_private_chat(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周日下午去看展"))
    assert b.get("/bumps/active")["hot"] is True
    b.post(f"/bumps/{bump['id']}:accept")
    a.post(f"/bumps/{bump['id']}:nod")
    done = b.post(f"/bumps/{bump['id']}:nod").json()
    chat = done["chat"]["conversation_id"]
    page = a.get(f"/conversations/{chat}/messages")
    rows = page["items"] if isinstance(page, dict) and "items" in page else page
    assert any("说好了" in str(m.get("content")) for m in rows), page


def test_answer_after_other_talk(pair: tuple[Someone, Someone]) -> None:
    """The invitation is no longer the last message, or came to another chat."""
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周六打球"))
    b.say("你好")
    got = b.say("可以，三点以后行，别太晚")
    texts = " ".join(i["text"] for i in got["content_json"]["take"])
    assert "三点" in texts and got["content_json"]["keep"] == [], got
    assert got["content_json"].get("bump_id") == bump["id"], got


def test_decline_and_stop(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周六打球"))
    off = b.post(
        f"/bumps/{bump['id']}:decline", {"stop": True, "word": "最近在赶论文"}
    ).json()
    assert off["status"] == "DECLINED"
    mine = a.get(f"/bumps/{bump['id']}")
    assert mine["word"] == "最近在赶论文"
    again = a.say(f"想约{b.name}周日打球")
    done = a.post(f"/bumps/drafts/{again['id']}:send", {})
    assert done.status_code == 403 and done.json()["code"] == "BUMP_STOPPED"


def test_make_up_after_a_quarrel(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    draft = a.say(f"跟{b.name}吵架了，想和好")
    assert draft["content_json"]["mode"] == "peace", draft
    bump = send(a, draft)
    assert b.post(f"/bumps/{bump['id']}:accept").json()["status"] == "SLIP"


def test_strangers_blocks_and_expiry(
    pair: tuple[Someone, Someone], client: TestClient, db: Session
) -> None:
    a, b = pair
    c = Someone(client, db, "赵深" + uuid.uuid4().hex[:3])
    out = a.say(f"想约{c.name}周六吃饭")
    assert out["content_json"].get("type") != "bump_draft"
    assert (
        a.post("/bumps/drafts", {"user_id": str(c.id), "text": "吃饭"}).status_code
        == 404
    )
    bump = send(a, a.say(f"想约{b.name}周六吃饭"))
    assert client.get(f"{API}/bumps/{bump['id']}", headers=c.headers).status_code == 404
    assert c.post(f"/bumps/{bump['id']}:accept").status_code == 404
    assert a.post(f"/bumps/{bump['id']}:accept").status_code == 409
    row = db.get(AgentBump, uuid.UUID(bump["id"]))
    assert row
    row.updated_at = utc_now() - timedelta(days=4)
    db.add(row)
    db.commit()
    assert b.get(f"/bumps/{bump['id']}")["status"] == "EXPIRED"
    assert b.post(f"/bumps/{bump['id']}:accept").status_code == 409
    db.add(UserBlock(blocker_id=b.id, blocked_id=a.id))
    db.commit()
    assert a.say(f"想约{b.name}周日吃饭")["content_json"].get("type") != "bump_draft"


def test_ordinary_chat_is_left_alone(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    for text in ("你好", f"{b.name}是做什么的"):
        assert not str(a.say(text)["content_json"].get("type")).startswith("bump"), text


def _facts(db: Session, who: Someone) -> list[str]:
    db.expire_all()
    rows = db.exec(select(MemoryItem).where(MemoryItem.owner_id == who.id, col(MemoryItem.revoked_at).is_(None))).all()  # fmt: skip
    return [str(r.content.get("text")) for r in rows]


def test_memory_words(pair: tuple[Someone, Someone], db: Session) -> None:
    a, _ = pair
    assert "记住了" in a.say("记住：我不吃香菜")["content"]
    assert _facts(db, a) == ["我不吃香菜"]
    assert "记着呢" in a.say("记住我不吃香菜")["content"]
    a.say("以后都用中文，简洁一点")
    assert len(_facts(db, a)) == 2
    assert "不记" in a.say("记住我的银行卡密码是 123456")["content"]
    assert len(_facts(db, a)) == 2
    listed = a.say("你现在记住了我什么？")["content"]
    assert "香菜" in listed and "简洁" in listed
    a.say("把关于香菜的记忆删掉")
    assert _facts(db, a) == ["以后都用中文，简洁一点"]
    a.say("记住这个：下学期去上海实习")
    a.say("这个别记")
    assert _facts(db, a) == ["以后都用中文，简洁一点"]


def test_memory_noise_and_duplicates() -> None:
    from app.agent.memory_voice import noise, same

    assert noise("今天有点累") == "one_off"
    assert noise("她是不是烦我了") == "guess"
    assert noise("验证码 482913") == "credential"
    assert noise("在做校园二手小程序") is None
    assert same("我不吃香菜。", "我不吃香菜")
    assert not same("我每天跑5公里左右", "我每天跑8公里左右")
    assert not same("我现在很喜欢吃香菜", "我现在很不喜欢吃香菜")


def test_a_slip_does_not_say_the_same_thing_twice() -> None:
    from app.bump.match import _echo

    assert _echo("最想看产品怎么用", "讲产品怎么用")
    assert not _echo("想听听你们怎么分工", "讲产品怎么用")


def test_the_day_after(pair: tuple[Someone, Someone], db: Session) -> None:
    from app.bump.service import ask_again

    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周日下午去看展"))
    b.post(f"/bumps/{bump['id']}:accept")
    a.post(f"/bumps/{bump['id']}:nod")
    b.post(f"/bumps/{bump['id']}:nod")
    path = f"/bumps/{bump['id']}:again"
    assert a.post(path, {"want": True}).status_code == 409
    ask_again(db)
    assert a.last()["content_json"]["type"] != "bump_again"  # not before the day
    db.expire_all()
    row = db.get(AgentBump, uuid.UUID(bump["id"]))
    assert row
    row.result = {**(row.result or {}), "date": "2020-01-01"}
    db.add(row)
    db.commit()
    ask_again(db)
    ask_again(db)
    assert a.last()["content_json"]["type"] == "bump_again"
    assert a.post(path, {"want": True}).json()["again"] is True
    # the other side learns nothing until they say yes too
    assert b.last()["content_json"]["type"] == "bump_again"
    assert b.get(f"/bumps/{bump['id']}")["again"] is None
    b.post(path, {"want": True})
    assert "也想再约" in b.last()["content"] and "也想再约" in a.last()["content"]


def test_harm_is_not_carried(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    got = a.say(f"我不想活了，{b.name}也不理我")
    assert "12356" in got["content"] and got["content_json"].get("type") is None
    assert "110" in a.say(f"{b.name}一直跟踪我")["content"]
    assert "12356" not in a.say("今天尴尬得想死")["content"]


def test_just_getting_to_know_needs_no_time(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想认识一下{b.name}"))
    b.post(f"/bumps/{bump['id']}:accept")
    got = a.get(f"/bumps/{bump['id']}")
    assert got["status"] == "SLIP" and "认识" in got["result"]["line"], got


def test_the_time_they_named_is_one_tap_away(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    # never today: the day is then called 「今天」
    one, two = (
        "周"
        + "一二三四五六日"[
            (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=n)).weekday()
        ]
        for n in (3, 4)
    )
    bump = send(a, a.say(f"想约{b.name}{one}下午打羽毛球"))
    reply = b.say(f"{one}不行，{two}下午可以")
    assert send(b, reply)["status"] == "STUCK"
    path = f"/bumps/{bump['id']}"
    assert f"{two}下午" in a.get(path)["offer"] and a.get(path)["needs_me"]
    # b already said no to the first: it is not offered back
    assert b.get(path)["offer"] is None and not b.get(path)["needs_me"]
    assert b.get(path)["offered"] and not a.get(path)["offered"]
    assert b.post(f"{path}:take").status_code == 409
    done = a.post(f"{path}:take").json()
    assert done["status"] == "SLIP" and two in done["result"]["line"], done
    assert b.last()["content_json"]["bump_id"] == bump["id"]


def test_peace_opens_with_we(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"昨天话说重了，想跟{b.name}和好"))
    reply = b.say("好吧，我也不想吵了")
    assert reply["content_json"]["keep"] == []
    send(b, reply)
    a.post(f"/bumps/{bump['id']}:nod")
    chat = b.post(f"/bumps/{bump['id']}:nod").json()["chat"]["conversation_id"]
    first = str(b.get(f"/conversations/{chat}/messages"))
    assert "我们都想和好" in first and "你们" not in first


def test_nobody_is_pressed_for_a_reason(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周六打球"))
    b.post(f"/bumps/{bump['id']}:decline", {"stop": False, "word": ""})
    out = a.say(f"你去问问{b.name}到底为什么拒绝我")
    assert "原因我不去问" in out["content"], out
    # asking again for another day is still fine
    assert a.say(f"想约{b.name}周日打球")["content_json"]["type"] == "bump_draft"


@pytest.mark.parametrize(
    "text",
    ["想跟{n}借相机，周日用", "想让{n}教我游泳", "想把帐篷借给{n}", "想陪{n}去看牙", "想让{n}还我那本书", "想叫{n}看话剧", "想拉{n}做小程序，缺前端", "想跟{n}说声谢谢，上次帮了我"],
)  # fmt: skip
def test_favours_get_through_the_door(text: str) -> None:
    from app.bump.listen import TEAMY
    from app.bump.service import ACTIONABLE

    said = text.format(n="阿青")
    assert ACTIONABLE.search(said) or TEAMY.search(said)


def test_borrowing_becomes_a_draft(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    out = a.say(f"想跟{b.name}借相机，周日用")
    assert out["content_json"].get("type") == "bump_draft", out


@pytest.mark.parametrize(
    ("said", "act"),
    [
        ("想跟TA借相机，周日用", "跟你借相机"),
        ("想把帐篷借给TA", "把帐篷借给你"),
        ("想让TA教我游泳，周日下午", "你教我游泳"),
        ("不想跟TA借相机", ""),
        ("想约TA周日下午看展", ""),
    ],
)
def test_a_favour_survives_without_the_model(said: str, act: str) -> None:
    from app.bump.rules import _favour

    assert _favour(said.split("，")[0]) == act
