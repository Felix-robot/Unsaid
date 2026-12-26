"""Ask whether the matter suits someone before saying who asks. The two questions stay apart, and the one who
asked cannot tell at which of them the answer was no."""

import json
import uuid
from typing import Any

from sqlmodel import Session

from app.bump.models import AgentBump
from tests.agent.test_bump import DAY, Someone, pair, send

__all__ = ["pair"]


def all_of(who: Someone, bump: dict[str, Any]) -> str:
    return json.dumps(
        [
            who.get(f"/bumps/{bump['id']}"),
            who.get("/bumps/active"),
            who.get(f"/agent/sessions/{who.sid}/messages"),
        ],
        ensure_ascii=False,
    )


def hides(a: Someone, seen: str) -> bool:
    return a.name not in seen and str(a.id) not in seen


def test_the_matter_first_then_the_person(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}{DAY}下午去看展，其实有点怕TA烦我"), blind=True)
    assert bump["blind"]
    seen = all_of(b, bump)
    assert hides(a, seen) and "看展" in seen and "有人" in seen, seen
    before = a.get(f"/bumps/{bump['id']}")
    calm = a.get("/bumps/active")
    now = b.post(f"/bumps/{bump['id']}:accept").json()
    assert now["status"] == "INVITED" and now["revealed"] and now["peer"]["name"] == a.name
    # the asker notices nothing of this step
    assert a.get(f"/bumps/{bump['id']}") == before and a.get("/bumps/active") == calm
    assert b.post(f"/bumps/{bump['id']}:accept").json()["status"] == "SLIP"


def test_a_no_reads_the_same_whatever_it_was_about(
    pair: tuple[Someone, Someone],
) -> None:
    a, b = pair
    got = []
    for knew in (False, True):
        bump = send(a, a.say(f"想约{b.name}{DAY}下午去看展"), blind=True)
        if knew:
            b.post(f"/bumps/{bump['id']}:accept")
        b.post(f"/bumps/{bump['id']}:decline", {"stop": False, "word": ""})
        if not knew:
            assert hides(a, all_of(b, bump))  # never told who it was
        view = a.get(f"/bumps/{bump['id']}")
        got.append({k: v for k, v in view.items() if k not in ("id", "updated_at", "line")})
    assert got[0] == got[1]
    # twice is enough
    third = a.say(f"想约{b.name}周一下午去看展")
    done = a.post(f"/bumps/drafts/{third['id']}:send", {"blind": True})
    assert done.status_code == 403 and done.json()["code"] == "BUMP_REST"


def test_an_answer_in_words_keeps_the_secret(
    pair: tuple[Someone, Someone], db: Session
) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}{DAY}下午去看展"), blind=True)
    draft = b.say("可以，三点以后行")
    assert draft["content_json"]["type"] == "bump_draft", draft
    assert hides(a, all_of(b, bump))
    first = send(b, draft)
    assert first["status"] == "INVITED" and first["revealed"]
    assert a.get(f"/bumps/{bump['id']}")["status"] == "INVITED"
    done = b.post(f"/bumps/{bump['id']}:accept").json()
    assert done["status"] == "SLIP" and "三点" in done["result"]["line"]
    row = db.get(AgentBump, uuid.UUID(bump["id"]))
    assert row is not None and row.rounds == 1


def test_naming_the_one_who_asked_gives_nothing_away(
    pair: tuple[Someone, Someone],
) -> None:
    a, b = pair
    b.follow(a)
    bump = send(a, a.say(f"想约{b.name}{DAY}下午去看展"), blind=True)
    draft = b.say(f"想约{a.name}周日去爬山")
    assert draft["content_json"]["type"] == "bump_draft"
    assert draft["content_json"]["bump_id"] is None
    # both asked for each other: now it is out in the open
    met = send(b, draft, blind=True)
    assert met["id"] == bump["id"] and not met["veiled"] and met["status"] != "INVITED"


def test_making_up_always_has_a_name(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"跟{b.name}吵架了，想和好"), blind=True)
    assert not bump["blind"] and a.name in all_of(b, bump)


def test_the_one_who_says_no_may_leave_the_door_open(
    pair: tuple[Someone, Someone],
) -> None:
    a, b = pair
    for day in ("周日", "周一", "周二"):  # not counted as a plain no
        bump = send(a, a.say(f"想约{b.name}{day}下午去看展"), blind=True)
        done = b.post(
            f"/bumps/{bump['id']}:decline", {"stop": False, "word": "换个时间可以"}
        )
        assert done.status_code == 200 and hides(a, all_of(b, bump))
        assert a.get(f"/bumps/{bump['id']}")["word"] == "换个时间可以"


def test_a_favour_is_asked_as_a_favour(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    bump = send(a, a.say(f"想跟{b.name}借相机，周日用"), blind=True)
    line = b.get(f"/bumps/{bump['id']}")["line"]
    assert line.startswith("有人想跟你借相机") and "聊聊" not in line, line


def test_a_stranger_must_say_who_they_are(
    pair: tuple[Someone, Someone], monkeypatch: Any
) -> None:
    from app.bump import service

    a, b = pair
    draft = a.say(f"想约{b.name}{DAY}下午去看展")
    assert draft["content_json"]["known"] is True
    monkeypatch.setattr(service, "known_ids", lambda *_: set())
    monkeypatch.setattr(service, "can_ask", lambda *_: True)
    bump = send(a, draft, blind=True)
    assert not bump["blind"] and b.get(f"/bumps/{bump['id']}")["peer"]["name"] == a.name
