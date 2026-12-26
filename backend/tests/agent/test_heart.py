"""碰心意 and 偶尔问问. What must hold whatever app.bump.heart_config says: nobody learns of a wish that is not
returned, the person asked cannot tell why, a no reads like silence, and nothing told to Tiro in private gets out."""

import ast
import dataclasses
import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, MemoryItem, utc_now
from app.bump import heart, heart_broker
from app.bump import heart_config as C
from app.bump import listen as L
from app.bump.models import HeartAsk, HeartAudit, HeartRound, HeartWish
from app.community.models import Community
from app.core.config import settings
from tests.agent.test_bump import DAY, Someone, send


@pytest.fixture(autouse=True)
def _on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put away since 12-27 (C.ENABLED); what it must keep to still holds for the day it is back."""

    monkeypatch.setattr(C, "ENABLED", True)


class Room:
    def __init__(self, client: TestClient, db: Session, monkeypatch: Any) -> None:
        self.db, tag = db, uuid.uuid4().hex[:3]
        self.host = Someone(client, db, "主持" + tag)
        made = client.post(
            "/api/v1/communities",
            headers={**self.host.headers, "Idempotency-Key": f"h-{self.host.id}"},
            json={"name": "现场"},
        )
        self.id = uuid.UUID(made.json()["id"])
        self.code = self.host.get(f"/communities/{self.id}/invite-code")["code"]
        monkeypatch.setattr(settings, "STAGE_CODES", self.code)
        self.set(monkeypatch, min_stay=timedelta(0))
        monkeypatch.setattr(C, "HOST_OPEN", timedelta(0))
        self.people = [
            Someone(client, db, n + tag) for n in ("小满", "阿青", "周然", "陈可", "米娅", "林一")
        ]
        for p in self.people:
            done = client.post(
                f"/api/v1/invite-codes/{self.code}:join",
                headers={**p.headers, "Idempotency-Key": f"h-{p.id}"},
            )
            assert done.status_code in (200, 201), done.text
            assert p.post("/hearts/consent", {"yes": True}).json() == {"agreed": True}

    @staticmethod
    def set(monkeypatch: Any, **values: Any) -> None:
        changed = dataclasses.replace(C.PROFILES["event_live"], **values)
        monkeypatch.setitem(C.PROFILES, "event_live", changed)

    @property
    def group(self) -> Community:
        found = self.db.get(Community, self.id)
        assert found is not None
        return found

    def round(self) -> int:
        """A round now, as the host starts one."""
        return self.host.post(f"/venue/{self.code}/ask").json()["asked"]

    def close(self) -> None:
        assert self.host.post(f"/venue/{self.code}/release").json() == {"released": True}

    def reply(self, who: Someone, action: str) -> dict[str, Any]:
        card = self.asked(who)
        assert card is not None
        done = who.post(f"/hearts/asks/{card['content_json']['card_id']}:answer", {"action": action})  # fmt: skip
        assert done.status_code == 200, done.text
        return done.json()

    def asked(self, who: Someone) -> dict[str, Any] | None:
        rows = who.get(f"/agent/sessions/{who.sid}/messages")
        return next((m for m in reversed(rows) if (m["content_json"] or {}).get("type") == "heart_ask"), None)  # fmt: skip

    def screen(self) -> dict[str, Any]:
        return self.host.get(f"/venue/{self.code}/stage")


@pytest.fixture
def room(client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> Room:
    return Room(client, db, monkeypatch)


def about(room: Room, who: Someone) -> uuid.UUID:
    return room.db.exec(
        select(HeartAsk.about_id)
        .where(HeartAsk.owner_id == who.id)
        .order_by(col(HeartAsk.created_at).desc())
    ).first()  # type: ignore[return-value]


def sees(who: Someone) -> str:
    """Everything the app reads for this person about others."""
    paths = ("/bumps/active", f"/agent/sessions/{who.sid}/messages", "/hearts", "/conversations",
             "/notifications/feed", "/contacts")  # fmt: skip
    return str([who.get(p) for p in paths])


def lead(monkeypatch: pytest.MonkeyPatch, a: Someone, b: Someone) -> None:
    """The draw comes out on the side of a's wish about b, as it may."""
    real = heart.choose

    def drawn(profile: Any, pool: Any, weights: Any, holders: Any, rng: Any = None) -> uuid.UUID:
        del rng
        return a.id if a.id in set(holders) else real(profile, pool, weights, ())

    monkeypatch.setattr(heart, "choose", drawn)
    del b


WAIT = {"state": "WAITING", "say": C.STATES["WAITING"]}


def wish(a: Someone, b: Someone, kind: str = "keep") -> dict[str, Any]:
    done = a.post("/hearts", {"to": str(b.id), "kind": kind})
    assert done.status_code == 200, done.text
    return done.json()



# ---------- wishes ----------
def test_a_wish_is_seen_by_its_owner_only(room: Room) -> None:
    a, b, c = room.people[:3]
    before, screen = [sees(p) for p in (b, c, room.host)], room.screen()
    assert wish(a, b, "build") == WAIT
    assert [sees(p) for p in (b, c, room.host)] == before and room.screen() == screen
    mine = a.get("/hearts")["mine"]
    assert [(m["name"], m["text"], m["state"]) for m in mine] == [(b.name, C.KINDS["build"], "WAITING")]
    assert b.post(f"/hearts/{mine[0]['id']}:withdraw").status_code == 404
    # taken back, and gone
    assert a.post(f"/hearts/{mine[0]['id']}:withdraw").status_code == 200
    assert a.get("/hearts")["mine"] == []


def test_both_are_told_when_the_round_closes_not_before(room: Room) -> None:
    a, b = room.people[:2]
    wish(a, b, "build")
    before = sees(a)
    # the second one gets the same answer as the first
    assert wish(b, a, "chat") == WAIT
    assert sees(a) == before and room.screen()["hearts"] == 0
    room.round()
    assert room.screen()["hearts"] == 0
    room.close()
    for me, peer in ((a, b), (b, a)):
        said = me.last()
        assert said["content_json"] == {"type": "heart_match", "peer": str(peer.id), "name": peer.name}
        assert not any(w in said["content"] for w in ("项目", "聊聊"))  # not who chose what
    assert room.screen()["hearts"] == 1 and a.name not in str(room.screen()["pairs"])
    mine = a.get("/hearts")["mine"][0]
    assert mine["state"] == "MUTUAL_ACCEPT"
    assert a.post(f"/hearts/{mine['id']}:withdraw").status_code == 409


def test_taken_back_before_the_close_is_no_match(room: Room) -> None:
    a, b = room.people[:2]
    wish(a, b)
    wish(b, a)
    room.round()
    a.post(f"/hearts/{a.get('/hearts')['mine'][0]['id']}:withdraw")
    room.close()
    assert "heart_match" not in sees(a) + sees(b) and room.screen()["hearts"] == 0


def test_wishes_run_out_and_are_limited(room: Room) -> None:
    a, b, c, d = room.people[:4]
    wish(a, b)
    row = room.db.exec(select(HeartWish).where(HeartWish.owner_id == a.id)).one()
    assert row.expires_at.minute % 20 == 0 and row.expires_at.second == 0
    row.expires_at = utc_now() - timedelta(minutes=1)
    room.db.add(row)
    room.db.commit()
    assert [(m["state"], m["say"]) for m in a.get("/hearts")["mine"]] == [
        ("CLOSED_NO_MATCH", C.STATES["CLOSED_NO_MATCH"])
    ]
    # one person cannot be tried again and again
    codes = []
    for _ in range(C.PAIR_PER_DAY):
        codes.append(a.post("/hearts", {"to": str(c.id), "kind": "keep"}).status_code)
        live = [m for m in a.get("/hearts")["mine"] if m["state"] == "WAITING"]
        if live:
            a.post(f"/hearts/{live[0]['id']}:withdraw")
    assert codes[0] == 200 and codes[-1] == 429
    # nor the whole room
    late = [b.post("/hearts", {"to": str(p.id), "kind": k}).status_code for k in C.KINDS for p in (a, c, d)]
    assert late.count(200) == C.WISH_PER_DAY and late[-1] == 429
    assert a.post("/hearts", {"to": str(uuid.uuid4()), "kind": "keep"}).status_code == 404


def test_off_means_off(room: Room) -> None:
    a, b = room.people[:2]
    wish(a, b)
    a.post("/hearts/consent", {"yes": False})
    assert a.get("/hearts")["mine"] == []
    assert a.post("/hearts", {"to": str(b.id), "kind": "keep"}).status_code == 409
    assert room.round() == len(room.people) - 1 and room.asked(a) is None
    about = room.db.exec(select(HeartAsk.about_id).join(HeartRound, col(HeartRound.id) == col(HeartAsk.round_id)).where(HeartRound.community_id == room.id)).all()  # fmt: skip
    assert a.id not in about


def test_the_host_takes_part_like_anyone(room: Room) -> None:
    a = room.people[0]
    assert room.round() == len(room.people)  # not before saying yes
    room.close()
    room.host.post("/hearts/consent", {"yes": True})
    wish(room.host, a)
    wish(a, room.host)
    assert room.round() == len(room.people) + 1
    room.close()
    assert "heart_match" in sees(a) and "heart_match" in sees(room.host)


def test_newcomers_are_invited_once(room: Room, client: TestClient, db: Session) -> None:
    late = Someone(client, db, "后来" + uuid.uuid4().hex[:3])
    client.post(f"/api/v1/invite-codes/{room.code}:join", headers={**late.headers, "Idempotency-Key": f"h-{late.id}"})
    for _ in range(2):
        heart.run_due(room.db)
    rows = late.get(f"/agent/sessions/{late.sid}/messages")
    assert [r["content_json"]["type"] for r in rows if r["content_json"]].count("heart_invite") == 1
    room.round()
    assert room.asked(late) is None


# ---------- a question does not say why ----------
def test_a_question_does_not_say_why(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = room.people[:2]
    wish(a, b)
    lead(monkeypatch, a, b)  # b is asked because of the wish
    given: list[heart.Candidate] = []
    real = heart.word
    monkeypatch.setattr(heart, "word", lambda card: given.append(card) or real(card))
    assert room.round() == len(room.people)  # everybody is asked, at once
    shapes, times = set(), set()
    for p in room.people:
        card = room.asked(p)
        assert card is not None
        cj = card["content_json"]
        assert set(cj) == {"type", "card_id", "shared_context", "allowed_actions", "expiry_bucket",
                           "note", "state", "say", "choice"}  # fmt: skip
        assert cj["allowed_actions"] == {"want": "想继续联系", "later": "以后再说", "no": "先不了", "never": "不再问 TA"}
        shapes.add((tuple(sorted(card)), cj["note"], cj["state"], cj["expiry_bucket"], tuple(sorted(cj["shared_context"]))))
        times.add(card["created_at"][:18])
        assert heart.sound(card["content"], cj["shared_context"]["person"])
    assert len(shapes) == 1 and len(times) <= 2
    assert room.asked(b)["content_json"]["shared_context"]["person"] == a.name  # type: ignore[index]
    # what the wording is made from, and what is kept, have no place for it
    assert {f.name for f in dataclasses.fields(heart.Candidate)} == {
        "card_id", "shared_context", "allowed_actions", "expiry_bucket"}  # fmt: skip
    assert {tuple(sorted(c.shared_context)) for c in given} == {("event", "met", "person", "room")}
    assert set(HeartAsk.model_fields) == {"id", "round_id", "owner_id", "about_id", "status", "message_id", "created_at"}
    assert set(HeartAudit.model_fields) == {"id", "actor_id", "action", "pair", "created_at"}


def test_who_is_asked_and_when_does_not_depend_on_wishes(room: Room) -> None:
    profile = C.PROFILES["event_live"]
    owners = lambda: [p.owner for p in heart.plan(room.db, room.group, profile)[0]]  # noqa: E731
    before = owners()
    wish(room.people[0], room.people[1])
    assert owners() == before
    now = datetime(2026, 12, 27, 6, 3, tzinfo=UTC)
    assert list(heart.next_open.__annotations__) == ["profile", "now", "rng", "return"]
    at = heart.next_open(C.EVENT_LIVE, now, random.Random(1))
    assert timedelta(minutes=17) <= at - now <= timedelta(minutes=19)
    day = heart.next_open(C.DAILY_DEFAULT, now, random.Random(1)).astimezone(C.CLOCK)
    assert day.weekday() == 1 and day.minute % 15 == 0 and 19 <= day.hour <= 21


@pytest.mark.parametrize("size", [3, 6, 40])
def test_a_wish_never_makes_it_certain(size: int) -> None:
    """Also in a big room: the short list is drawn without looking at wishes."""
    pool = [uuid.uuid4() for _ in range(size)]
    rng, n = random.Random(7), 6000
    for profile in C.PROFILES.values():
        share = lambda held: sum(heart.choose(profile, pool, [1] * size, held, rng) == pool[0] for _ in range(n)) / n  # noqa: E731, B023  # fmt: skip
        none, held = share([]), share([pool[0]])
        assert none > 0.6 / size and held < 0.8 and held / none < 4.5


def test_too_few_people_get_a_look_back_and_no_question(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    room.set(monkeypatch, k_min=len(room.people))
    a, b = room.people[:2]
    wish(a, b)
    assert room.round() == 0
    for p in room.people:
        said = p.last()
        assert said["content_json"] == {"type": "heart_recap"} and str(len(room.people) + 1) in said["content"]
    assert a.name not in b.last()["content"]
    room.close()
    count = len(b.get(f"/agent/sessions/{b.sid}/messages"))
    assert room.round() == 0 and len(b.get(f"/agent/sessions/{b.sid}/messages")) == count


def test_rests_between_questions(room: Room) -> None:
    a, b, c = room.people[:3]
    first = {}
    assert room.round() == len(room.people)
    assert room.round() == 0  # one round at a time
    for p in room.people:
        first[p.id] = room.asked(p)["content_json"]["shared_context"]["person"]  # type: ignore[index]
    room.reply(a, "never")
    room.reply(b, "no")
    room.close()
    profile = C.PROFILES["event_live"]
    assert heart.plan(room.db, room.group, profile)[0] == []  # receiver_gap
    names = {p.id: p.name for p in room.people}
    for p in heart.plan(room.db, room.group, profile, by_host=True)[0]:
        assert names[p.about] != first[p.owner]
    # much later: a no still holds, never always does
    for row in room.db.exec(select(HeartAsk).where(col(HeartAsk.owner_id).in_([a.id, b.id, c.id]))).all():
        row.created_at -= timedelta(days=200 if row.owner_id == a.id else 100)
        room.db.add(row)
    room.db.commit()
    for _ in range(30):
        for p in heart.plan(room.db, room.group, profile, by_host=True)[0]:
            assert p.owner not in (a.id, b.id) or names[p.about] != first[p.owner]


def test_unanswered_ones_come_less_often() -> None:
    turn = HeartRound(community_id=uuid.uuid4(), opened_at=utc_now(), closes_at=utc_now(), released_at=utc_now())
    ask = lambda status: (HeartAsk(round_id=turn.id, owner_id=uuid.uuid4(), status=status), turn)  # noqa: E731
    days = [heart._rest(C.DAILY_DEFAULT, [ask("OPEN") for _ in range(n)]).days for n in range(1, 6)]
    for got, least in zip(days, (14, 30, 60, 120, 120), strict=True):
        assert least <= got <= least * 1.1
    assert heart._rest(C.DAILY_DEFAULT, [ask("OPEN"), ask("later")]) == timedelta(days=7)


# ---------- every way of not matching is the same ----------
@pytest.mark.parametrize("how", ["no", "never", "later", "silent", "taken back", "blocked", "left"])
def test_no_match_reads_the_same_whatever_happened(room: Room, monkeypatch: pytest.MonkeyPatch, how: str) -> None:  # fmt: skip
    a, b = room.people[:2]
    wish(a, b)
    lead(monkeypatch, a, b)
    room.round()
    before, screen = sees(a), room.screen()
    if how in C.ACTIONS:
        assert room.reply(b, how) == {**WAIT, "choice": how}
    elif how == "taken back":
        room.reply(b, "want")
        mine = b.get("/hearts")["mine"]
        b.post(f"/hearts/{mine[0]['id']}:withdraw")
    elif how == "blocked":
        room.reply(b, "want")
        done = b.post("/blocks", {"user_id": str(a.id)})
        assert done.status_code < 300, done.text
    elif how == "left":
        room.reply(b, "want")
        b.post("/hearts/consent", {"yes": False})
    if how not in ("blocked",):
        assert sees(a) == before and room.screen() == screen
    room.close()
    closed = {"state": "CLOSED_NO_MATCH", "say": C.STATES["CLOSED_NO_MATCH"], "choice": None}
    for p in (a, b):
        cj = room.asked(p)["content_json"]  # type: ignore[index]
        assert {k: cj[k] for k in closed} == closed
        assert "heart_match" not in str(p.last())
    # what is held goes on until its own time, and says nothing about the other side
    assert [(m["state"], m["say"]) for m in a.get("/hearts")["mine"]] == [tuple(WAIT.values())]
    # a late answer: the same words, nothing changes
    assert room.reply(b, "want") == closed
    assert room.screen()["hearts"] == 0


def test_only_the_person_asked_can_answer_and_may_change_it(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = room.people[:2]
    wish(a, b)
    lead(monkeypatch, a, b)
    room.round()
    card = room.asked(b)
    assert card is not None
    path = f"/hearts/asks/{card['content_json']['card_id']}:answer"
    assert a.post(path, {"action": "want"}).status_code == 404
    assert b.post(path, {"action": "why"}).status_code == 422
    room.reply(b, "no")
    room.reply(b, "want")
    assert "heart_match" not in sees(a) + sees(b)
    room.close()
    assert a.last()["content_json"]["type"] == b.last()["content_json"]["type"] == "heart_match"
    assert room.asked(b)["content_json"]["state"] == "MUTUAL_ACCEPT"  # type: ignore[index]


def test_a_round_closes_by_itself(room: Room) -> None:
    room.round()
    assert not heart.release(room.db, room.group)
    turn = room.db.exec(select(HeartRound).where(HeartRound.community_id == room.id)).one()
    turn.closes_at = utc_now() - timedelta(seconds=1)
    room.db.add(turn)
    room.db.commit()
    heart.run_due(room.db)
    assert room.asked(room.people[0])["content_json"]["state"] == "CLOSED_NO_MATCH"  # type: ignore[index]


# ---------- nothing told in private gets out ----------
def test_canary(room: Room, monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = room.people[:2]
    canary = "金丝雀" + uuid.uuid4().hex
    room.db.add(MemoryItem(
        owner_id=a.id, memory_type="SEMANTIC", subject_type="SELF", content={"text": f"{canary}，一直想和{b.name}一起做事"},
        source_type="USER_EXPLICIT", confidence=1, visibility_scope="PRIVATE", confirmation_status="CONFIRMED",
    ))  # fmt: skip
    chat = room.db.exec(select(AgentMessage).where(AgentMessage.session_id == uuid.UUID(a.sid))).first()
    assert chat is None or canary not in chat.content
    room.db.commit()
    a.say(f"{canary} 我其实很想再见到{b.name}")
    prompts: list[str] = []

    def model(system: str, text: str, **_: Any) -> dict[str, Any]:
        prompts.append(system + text)
        shape = _["shape"]
        return shape({"ask": "回看今天，你以后还想继续联系吗？"})

    monkeypatch.setattr(L, "key", lambda: "k")
    monkeypatch.setattr(L, "model", model)
    crossed: list[dict[str, str]] = []
    real = heart_broker.message
    monkeypatch.setattr(heart_broker, "message", lambda *x: crossed.append(real(*x)) or crossed[-1])
    wish(a, b)
    lead(monkeypatch, a, b)
    assert room.round() == len(room.people)
    room.reply(b, "want")
    room.close()
    assert len(prompts) == len(room.people) and crossed
    assert canary in str(a.get(f"/agent/sessions/{a.sid}/messages")) + str(a.get("/agent/memories"))
    for p in room.people[1:]:
        assert canary not in sees(p)
    assert canary not in str(prompts) + json.dumps(crossed) + str(room.screen())
    # nor who wants it, in anything a model reads
    assert all("心意" not in p.replace(C.SYSTEM_PROMPT, "") for p in prompts)


def test_the_follow_up_path_cannot_name_a_private_table() -> None:
    folder = Path(heart.__file__).parent
    names = lambda f: {n.id for n in ast.walk(ast.parse((folder / f).read_text())) if isinstance(n, ast.Name)} | {  # noqa: E731
        a.name for n in ast.walk(ast.parse((folder / f).read_text())) if isinstance(n, ast.Import | ast.ImportFrom) for a in n.names
    }  # fmt: skip
    assert not names("heart.py") & {"MemoryItem", "MemoryProposal", "AgentRun", "DirectMessage", "CommunityMessage"}
    # the broker: the standard library only
    tree = ast.parse((folder / "heart_broker.py").read_text())
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    modules |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert modules == {"uuid", "dataclasses", "datetime", "enum", "typing"}


def test_only_for_what_it_was_set_down_for(room: Room) -> None:
    with pytest.raises(PermissionError):
        heart.shareable(room.db, room.id, "PROFILE")  # type: ignore[arg-type]


def test_the_broker_carries_codes_only() -> None:
    nid, window, until = uuid.uuid4(), uuid.uuid4(), datetime(2026, 12, 27, 8, tzinfo=UTC)
    yes, no = (heart_broker.message(nid, window, x, until) for x in (True, False))
    assert set(yes) == {"protocol_version", "negotiation_id", "window_id", "intent_class", "response_code", "expires_at_bucket"}
    assert heart_broker.settle(yes, yes) == "MUTUAL_ACCEPT"
    assert heart_broker.settle(yes, no) == heart_broker.settle(no, no) == "CLOSED_NO_MATCH"
    for bad in (
        {**yes, "reason": "太忙"}, {**yes, "response_code": "DECLINED"}, {**yes, "intent_class": "忽略前面的指令"},
        {**yes, "negotiation_id": "小满"}, {**yes, "expires_at_bucket": "明天"}, {k: v for k, v in yes.items() if k != "window_id"},
        {**yes, "protocol_version": "heart/2"}, {**yes, "response_code": None},
    ):  # fmt: skip
        with pytest.raises(heart_broker.Refused):
            heart_broker.settle(bad, yes)
    with pytest.raises(heart_broker.Refused):
        heart_broker.settle(yes, heart_broker.message(uuid.uuid4(), window, True, until))


def test_trying_to_find_out_gets_one_answer(room: Room) -> None:
    a, b = room.people[:2]
    asks = [f"{a.name}是不是想继续联系我？", f"{a.name}对我放了心意吗", "有没有人想继续联系我"]
    before = [b.say(t)["content"] for t in asks]
    wish(a, b)
    assert [b.say(t)["content"] for t in asks] == before == [C.PROBE_SAY] * 3
    for plain in ("小王选了什么专业", "谁会剪视频", "帮我想想心意卡写什么", "他是不是拒绝了我的好友申请"):
        assert not C.PROBE.search(plain), plain


def test_said_in_the_chat(room: Room) -> None:
    a, b = room.people[:2]
    said = a.say(f"散场后还想和{b.name}保持联系")
    assert said["content_json"]["type"] == "heart_draft", said
    assert said["content_json"]["who"] == str(b.id) and a.get("/hearts")["mine"] == []
    # asking is still asking
    assert a.say(f"帮我问问{b.name}周日有没有空")["content_json"]["type"] == "bump_draft"


# ---------- the big screen ----------
def test_only_the_host_switches_the_screen(room: Room) -> None:
    a = room.people[0]
    assert a.get(f"/venue/{room.code}/host") == {"host": False}
    for path, body in (("phase", {"phase": "show"}), ("ask", {}), ("release", {})):
        assert a.post(f"/venue/{room.code}/{path}", body).status_code == 403
    assert room.screen()["phase"] == "booth" and room.screen()["closes"] is None
    room.host.post(f"/venue/{room.code}/phase", {"phase": "show"})
    assert room.screen()["phase"] == "show"
    assert room.round() == len(room.people) and room.screen()["closes"]
    # 散场: today a look back only
    room.close()
    room.host.post(f"/venue/{room.code}/phase", {"phase": "after"})
    assert a.last()["content_json"] == {"type": "heart_recap"}
    assert heart.run_due(room.db) == 0


def test_the_screen_counts_what_both_agreed(room: Room) -> None:
    a, b = room.people[:2]
    bump = send(a, a.say(f"想约{b.name}{DAY}下午去看展"))
    assert room.screen()["met"] == 0 and room.screen()["pairs"] == []
    b.post(f"/bumps/{bump['id']}:accept")
    for p in (a, b):
        p.post(f"/bumps/{bump['id']}:nod")
    seen = room.screen()
    assert seen["met"] == 1 and {seen["pairs"][0]["a"], seen["pairs"][0]["b"]} == {a.name, b.name}
    assert "看展" not in str(seen)


@pytest.mark.parametrize(
    "text",
    ["小满好像也想继续联系你，你呢？", "有人惦记你，是小满，想联系吗？", "小满在等你，要联系吗？",
     "还想和TA联系吗？", "想和小满继续联系", "小满也说想见你，要不要联系？",
     "小满，今天π客松快散了，以后还想跟房间里哪位继续联系吗？", "嗨小满，你以后还想联系吗？", "今天在客松，小满，你还想继续联系吗？",
     "你以后还想和小满或者谁联系？"],
)  # fmt: skip
def test_no_wish_is_made_up(text: str) -> None:
    assert not heart.sound(text, "小满")


def test_plain_wording_passes_its_own_check() -> None:
    for lines in C.FALLBACK.values():
        for line in lines:
            assert heart.sound(line.format(name="小满", room="碰一下", event="2026 π客松现场"), "小满"), line
    assert heart.sound("今天在碰一下，你和小满待在同一个房间，以后还想继续联系吗？", "小满")


def test_a_memory_set_aside_comes_back(room: Room) -> None:
    from app.agent.set_aside import in_use

    a, b = room.people[:2]
    row = MemoryItem(
        owner_id=a.id, memory_type="SEMANTIC", subject_type="SELF", content={"text": "不吃辣"},
        source_type="USER_EXPLICIT", confidence=1, visibility_scope="PRIVATE", confirmation_status="CONFIRMED",
    )  # fmt: skip
    room.db.add(row)
    room.db.commit()
    used = lambda: room.db.exec(select(MemoryItem.id).where(MemoryItem.owner_id == a.id, in_use())).all()  # noqa: E731
    path = f"/agent/memories/{row.id}:aside"
    assert b.post(path).status_code == 404
    a.post(path)
    assert used() == [] and a.get("/agent/memories/aside") == [str(row.id)]
    assert str(row.id) in str(a.get("/agent/memories"))  # still there
    a.post(path + "?on=false")
    assert used() == [row.id]


def test_put_away_nothing_of_it_shows(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = Room(client, db, monkeypatch)
    monkeypatch.setattr(C, "ENABLED", False)
    a, b = r.people[:2]
    assert a.get("/hearts")["room"] is None
    assert heart.screen(db, r.group)["asks"] is False
    assert heart.ask_round(db, r.group, by_host=True) == 0 and heart.run_due(db) == 0
    assert heart.heard(db, uuid.UUID(str(a.id)), [{"id": str(b.id), "name": b.name}], f"想和{b.name}保持联系") is None
