"""Talking it over with one's own Tiro: listens first, lays it out, two equal ways on; nothing leaves."""

from typing import Any

import pytest

from app.bump import inner
from tests.agent.test_bump import DAY, Someone, pair, send

__all__ = ["pair"]
OPENERS = ("想见 TA，又怕打扰", "那句话，我想了很久", "不知道我们现在算什么", "其实很想拒绝", "只是想说说")  # fmt: skip


@pytest.fixture
def says(monkeypatch: Any) -> list[dict[str, Any]]:
    queue: list[dict[str, Any]] = []
    monkeypatch.setattr(inner.L, "model", lambda *_a, **_k: queue.pop(0))
    return queue


@pytest.mark.parametrize("text", OPENERS)
def test_every_opener_starts_the_talk(
    pair: tuple[Someone, Someone], says: list[dict[str, Any]], text: str
) -> None:
    says.append({"say": "是想对谁说的？", "done": False})
    out = pair[0].say(text)
    assert out["content_json"] == {"type": inner.TYPE} and out["content"]


def test_listen_then_lay_out_then_ask(
    pair: tuple[Someone, Someone], says: list[dict[str, Any]]
) -> None:
    a, b = pair
    says += [
        {"say": "怕打扰TA什么？", "done": False},
        {"say": "我放在一起，你看看", "done": True, "saw": ["昨天没回我", "TA 生病了"], "guess": ["嫌我烦"], "want": "想见一面"},
    ]  # fmt: skip
    a.say("想见 TA，又怕打扰")
    card = a.say(f"是{b.name}，昨天没回我，我猜是嫌我烦，其实就想见一面")[
        "content_json"
    ]
    assert card["type"] == "bump_split" and card["who"] == str(b.id)
    assert card["saw"] == ["昨天没回我"]  # what was never said is dropped
    assert card["want"] == "想见一面" and card["ask"]
    assert b.get("/bumps/active")["open"] == []  # nothing has left
    assert a.say("先放着吧")["content"] == inner.RESTED


def test_a_refusal_offers_no_asking(
    pair: tuple[Someone, Someone], says: list[dict[str, Any]]
) -> None:
    a, b = pair
    says.append({"say": "放在一起了", "done": True, "saw": [], "guess": [], "want": "其实很想拒绝"})  # fmt: skip
    card = a.say(f"其实很想拒绝{b.name}")["content_json"]
    assert card["ask"] == ""


def test_advice_nobody_asked_for_is_replaced(says: list[dict[str, Any]]) -> None:
    says += [{"say": "你可以直接问TA一句", "done": False}] * 2
    assert "直接" not in inner.talk("好累，TA没回我", [], "林一", 0)["say"]
    assert "直接" in inner.talk("TA没回我，怎么办", [], "林一", 0)["say"]


def test_what_there_is_to_ask() -> None:
    assert inner.to_ask("我想她小声点") == "我想她小声点"
    assert inner.to_ask("我想要一个说法") == "找个时间聊聊"
    assert inner.to_ask("想安静两天") == inner.to_ask("就是不想去了") == ""


def test_danger_goes_first() -> None:
    assert inner.talk("好累，不想活了", [], "林一", 0) == {"say": inner.U.HELP, "card": None}  # fmt: skip


def test_other_things_and_real_asks_pass_through(
    pair: tuple[Someone, Someone], says: list[dict[str, Any]]
) -> None:
    a, b = pair
    says += [{"say": "嗯", "done": False}, {"other": True, "say": ""}]
    a.say("只是想说说")
    out = a.say("牛顿第二定律是什么")
    assert (out["content_json"] or {}).get("type") != inner.TYPE
    out = a.say(f"想约{b.name}{DAY}下午去看展，又怕打扰TA")
    assert out["content_json"]["type"] == "bump_draft"


@pytest.mark.parametrize(
    ("said", "wish"),
    [
        ("其实就是想一起吃顿饭", True),
        ("我想要一个说法", True),
        ("就是不想去了", True),
        ("我还是想跟她好好的", True),
        ("想安静两天", True),
        ("只是想说说", False),
        ("那句话，我想了很久", False),
        ("就是谁都要顾着", False),
    ],
)
def test_saying_what_they_want_ends_the_questions(said: str, wish: bool) -> None:
    assert bool(inner.WISH.search(said)) is wish


def test_an_open_invitation_does_not_take_over_the_talk(
    pair: tuple[Someone, Someone], says: list[dict[str, Any]]
) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}{DAY}下午去看展"), blind=True)
    b.get(f"/bumps/{bump['id']}")
    says += [
        {"say": "想拒绝的是什么？", "done": False},
        {"say": "", "done": True, "saw": [], "guess": [], "want": "不想去聚餐了"},
    ]
    b.post("/agent/sessions", {})
    b.sid = b.post("/agent/sessions", {}).json()["id"]
    b.say("只是想说说")
    out = b.say("就是不想去聚餐了")
    assert out["content_json"]["type"] == "bump_split", out
    assert a.get(f"/bumps/{bump['id']}")["status"] == "INVITED"
