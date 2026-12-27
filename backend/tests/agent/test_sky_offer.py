"""Tiro 说「要我去问问 TA 吗」，回一句「可以」就去问；不再掉进旧的找人。"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.agent.models import AgentMessage
from app.agent.providers import FakeLLMProvider
from app.bump import sky
from tests.agent.test_sky import Sky


@pytest.fixture
def two(client: TestClient, db: Session) -> tuple[Sky, Sky]:
    a = Sky(client, db, "林一" + uuid.uuid4().hex[:3])
    b = Sky(client, db, "周然" + uuid.uuid4().hex[:3])
    a.follow(b)
    return a, b


def _tiro_says(a: Sky, db: Session, text: str, **card: Any) -> None:
    a.say("想和人讲话了")
    row = db.get(AgentMessage, uuid.UUID(a.last()["id"]))
    assert row is not None
    db.refresh(row)
    row.content, row.content_json = text, card
    db.add(row)
    db.commit()


@pytest.fixture
def plans(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    seen: list[tuple[str, str]] = []

    def plan(_s: Any, _u: Any, text: str, person: dict[str, Any], _t: Any) -> Any:
        seen.append((person["name"], text))
        return "写好了", {}

    monkeypatch.setattr(sky, "plan", plan)
    return seen


@pytest.mark.parametrize("yes", ["可以", "好啊", "嗯嗯，去问吧", "行，你去问问TA", "OK", "要"])
def test_yes_goes_to_the_one_tiro_named(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]], yes: str
) -> None:
    a, b = two
    _tiro_says(a, db, f"好。要我去问问 {b.name} 这会儿有没有空，聊两句？")
    assert a.say(yes)["content"] == "写好了"
    assert plans == [(b.name, f"帮我去问问 {b.name} 这会儿有没有空，聊两句")]


def test_yes_to_the_offer_under_an_answer(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]]
) -> None:
    a, b = two
    _tiro_says(a, db, "挺想的吧。", type=sky.LAMP, who=str(b.id), name=b.name, offer=True)
    a.say("可以")
    assert plans == [(b.name, "想和人讲话了")]


@pytest.mark.parametrize("no", ["不用了", "算了", "可以是可以，但我有点怕", "好累"])
def test_anything_else_is_not_a_yes(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]], no: str
) -> None:
    a, b = two
    _tiro_says(a, db, f"要我去问问{b.name}吗？")
    a.say(no)
    assert plans == []


def test_yes_without_an_offer_reaches_nobody(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]]
) -> None:
    a, b = two
    _tiro_says(a, db, f"{b.name}听起来挺忙的。要我查一下天气吗？")
    a.say("可以")
    assert plans == []


def test_the_model_cannot_start_a_search(
    two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch
) -> None:
    a, _ = two
    seen: list[set[str]] = []
    real = FakeLLMProvider.decide

    def decide(self: Any, *, messages: Any, tools: Any, checkpoint: Any) -> Any:
        seen.append({t["function"]["name"] for t in tools})
        return real(self, messages=messages, tools=tools, checkpoint=checkpoint)

    monkeypatch.setattr(FakeLLMProvider, "decide", decide)
    for text in ("想和人讲话了", "我想找人聊聊天", "我想找合作伙伴做点事"):
        assert a.say(text)["content_json"].get("type") != "people_search"
    assert seen and not any({"find_people", "publish_request", "create_request_draft"} & s for s in seen)


def test_a_plain_search_still_works_and_empty_is_one_line(two: tuple[Sky, Sky]) -> None:
    a, _ = two
    got = a.say("帮我找一个会修古董钟表的同学")
    assert "需求" not in got["content"]
    if not got["content_json"].get("count"):
        assert got["content_json"].get("type") != "people_search"


@pytest.mark.parametrize("text", ["帮我找个会剪视频的", "我想找人聊聊天", "想约个队友一起做项目", "帮我找一个会剪辑的同学"])
def test_somebody_is_not_the_last_one_named(
    two: tuple[Sky, Sky], plans: list[tuple[str, str]], text: str
) -> None:
    a, b = two
    a.say(f"{b.name}今天请我喝了奶茶")
    a.say(text)
    assert plans == []


@pytest.mark.parametrize(
    "name,said,plain",
    [
        ("妈妈", "", True), ("老爸", "", True), ("王老师", "", True), ("室友", "", True),
        ("周然", "我室友周然总不倒垃圾", True), ("周然", "周然是我的大学同学", True),
        ("周然", "想约周然吃饭", False), ("Ice", "", False), ("马姐姐姐", "", False),
    ],
)  # fmt: skip
def test_the_name_already_says_who_it_is(name: str, said: str, plain: bool) -> None:
    assert sky._plain_who(name, said) is plain


@pytest.mark.parametrize("text", ["帮我跟{}说一声，我想买本新的书还她", "帮我请{}看一下我的简历"])
def test_never_asks_who_mum_is(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    a = Sky(client, db, "小满" + uuid.uuid4().hex[:3])
    mum = Sky(client, db, "妈妈")
    a.follow(mum)
    from app.bump import listen

    real = listen.model
    asked: list[str] = []

    def model(system: str, user: str, *, shape: Any, **more: Any) -> Any:
        if f"替{a.name}" not in system and "lack" not in system:
            return real(system, user, shape=shape, **more)
        asked.append(user)
        if "不再问我了" not in user:
            return shape({"lack": "妈妈是你什么人？"})
        return shape({"act": "收下新买的书", "open": "妈，我想买本新的书还你，简历也想请你看一下。"})

    monkeypatch.setattr(listen, "model", model)
    got = a.say(text.format("妈妈"))
    assert asked and "什么人" not in got["content"]


def test_what_for_was_said_just_before(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]]
) -> None:
    a, b = two
    _tiro_says(a, db, f"那正好，约{b.name}吃顿饭。要不要我去问问 TA？")
    a.say("可以")
    assert plans == [(b.name, f"那正好，约{b.name}吃顿饭，帮我去问问 TA")]


@pytest.mark.parametrize("more", ["帮我找TA吧", "就约今晚吧", "周末吧"])
def test_a_yes_that_says_more(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]], more: str
) -> None:
    a, b = two
    _tiro_says(a, db, f"要不要我去问问 {b.name} 有没有空聊聊？")
    a.say(more)
    assert plans == [(b.name, f"帮我去问问 {b.name} 有没有空聊聊，{more}")]


@pytest.mark.parametrize("no", ["今晚没空", "今晚好累", "别找TA", "换个人吧", "今晚要写作业", "不约TA"])
def test_a_no_that_says_more(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]], no: str
) -> None:
    a, b = two
    _tiro_says(a, db, f"要不要我去问问 {b.name} 有没有空聊聊？")
    a.say(no)
    assert plans == []


@pytest.mark.parametrize("text", ["那帮我找个人聊聊", "有没有人能陪我说说话", "想找人一起吃个饭"])
@pytest.mark.parametrize("offer", ["要不要我去问问 {} 有没有空？", "{}听起来挺好的。"])
def test_looking_for_someone_asks_about_the_one_just_named(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]], text: str, offer: str
) -> None:
    a, b = two
    _tiro_says(a, db, offer.format(b.name))
    got = a.say(text)
    assert got["content"] == f"是刚说的{b.name}吗？要我去问问 TA 吗？"
    assert plans == []
    a.say("是的")
    assert plans == []  # written at once, without the model
    card = a.last()["content_json"]
    assert card["type"] == "bump_draft" and card["name"] == b.name
    assert card["open"].startswith("这两天有空吗？想找你") and text[-1] in card["open"]
    assert "我" not in card["take"][0]["text"]


@pytest.mark.parametrize("text", ["帮我找个会剪视频的同学", "帮我找别人聊聊"])
def test_a_skill_or_someone_else_is_not_the_one_just_named(
    two: tuple[Sky, Sky], db: Session, plans: list[tuple[str, str]], text: str
) -> None:
    a, b = two
    _tiro_says(a, db, f"要不要我去问问 {b.name} 有没有空？")
    assert "刚说的" not in a.say(text)["content"]
    assert plans == []


def test_the_day_they_said_goes_along(two: tuple[Sky, Sky], db: Session) -> None:
    a, b = two
    _tiro_says(a, db, f"{b.name}听起来挺好的。")
    a.say("明天下午想找个人喝咖啡")
    a.say("是")
    card = a.last()["content_json"]
    assert "想找你一起喝咖啡" in card["open"] and not card["open"].startswith("这两天")
    assert len(card["take"]) > 1
