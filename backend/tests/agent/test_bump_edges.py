"""What a review found (12-26): who may read what, words that only look like a command, blocks, races."""

import datetime as dt
import uuid
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agent.models import AiTokenUsage, UserBlock
from app.bump import daily, listen, match, rules, service
from app.content.models import Follow
from app.content.profiles import PublicProfile
from tests.agent.test_bump import Someone, pair, send

__all__ = ["pair"]


def test_a_one_way_follower_or_stranger_does_not_read_the_answer(
    pair: tuple[Someone, Someone], db: Session
) -> None:
    a, b = pair
    db.add(
        PublicProfile(user_id=b.id, handle="p" + uuid.uuid4().hex[:8], display_name=b.name, headline="前端", bio="前端", visibility="PUBLIC", recommend_visible=True, search_visible=True)
    )  # fmt: skip
    daily.keep(db, b.id, "watch", "最近想看展", True, True)
    db.commit()
    assert "看展" not in a.say(f"想约{b.name}")["content"]
    db.add(Follow(follower_id=b.id, followee_id=a.id))
    db.commit()
    a.sid = a.post("/agent/sessions", {}).json()["id"]
    assert "看展" in a.say(f"想约{b.name}")["content"]


@pytest.mark.parametrize(
    "text",
    [
        "我在跟踪一个科研项目的进度，帮我列个表",
        "我想死磕这道高数题，怎么入手",
        "帮我写一篇关于家暴的论文提纲",
        "防止自残的班会稿怎么写",
        "我想叫外卖，有什么推荐",
        "想问问老师，怎么选课",
        "帮我约教室",
        "以后就业方向怎么选",
        "把这段话里关于实习的内容删掉，再润色一下：我实习很开心",
        "今天尴尬得想死",
        "老板威胁说不发工资，但没有威胁我",
    ],
)
def test_ordinary_words_stay_with_the_agent(
    client: TestClient, db: Session, text: str
) -> None:
    a = Someone(client, db, "林一")
    a.say("记住我在字节实习")
    got = a.say(text)["content"]
    for sign in ("12356", "110", "还没有「", "记住了", "删掉了"):
        if text.startswith("老板"):
            continue
        assert sign not in got, got
    assert "字节" in a.say("你现在记住了我什么？")["content"]


@pytest.mark.parametrize("text", ["我不想活了", "真的想死", "我想自杀", "想死算了"])
def test_harm_is_heard(text: str) -> None:
    assert rules.harm(text)


@pytest.mark.parametrize("text", ["他一直跟踪我", "我被家暴了", "有人威胁我"])
def test_threat_is_heard(text: str) -> None:
    assert rules.threat(text)


def test_a_block_clears_both_sides(pair: tuple[Someone, Someone], db: Session) -> None:
    a, b = pair
    bump = send(a, a.say(f"想约{b.name}周日下午去看展"))
    assert b.get("/bumps/active")["waiting"] == 1
    db.add(UserBlock(blocker_id=b.id, blocked_id=a.id))
    db.commit()
    for who in pair:
        now = who.get("/bumps/active")
        assert now["waiting"] == 0 and now["open"] == []
        path = f"/api/v1/bumps/{bump['id']}"
        assert who.client.get(path, headers=who.headers).status_code == 404


def test_private_words_in_a_search_do_not_crash(pair: tuple[Someone, Someone]) -> None:
    a, b = pair
    for text in ("帮我找个懂分手心理学的人", "找人一起做心动小程序"):
        done = a.post("/bumps/drafts", {"user_id": str(b.id), "text": text})
        assert done.status_code == 200, done.text
        card = a.last()["content_json"]
        assert "分手" not in str(card["take"]) and "心动" not in str(card["take"])


def test_a_draft_sent_while_tiro_listens_stays_sent(
    pair: tuple[Someone, Someone], db: Session, monkeypatch: Any
) -> None:
    a, b = pair
    draft = a.say(f"想约{b.name}周日下午去看展")
    real = listen.listen

    def slow(*args: Any) -> Any:
        send(a, draft)
        return real(*args)

    monkeypatch.setattr(listen, "listen", slow)
    db.rollback()
    got = service.hear(
        db, user_id=a.id, session_id=uuid.UUID(a.sid), seq=99, text="改成周六下午"
    )
    db.commit()
    assert got and "已经处理" in got[0]
    rows = a.get(f"/agent/sessions/{a.sid}/messages")
    card = next(m for m in rows if m["id"] == draft["id"])["content_json"]
    assert card["status"] == "sent" and card["bump_id"]


def test_model_use_is_counted(
    pair: tuple[Someone, Someone], db: Session, monkeypatch: Any
) -> None:
    a, b = pair
    monkeypatch.setattr(listen, "run_json_task", lambda *_a, **_k: ({}, 321))
    monkeypatch.setattr(listen, "key", lambda: True)
    a.say(f"想约{b.name}周日下午去看展")
    rows = db.exec(select(AiTokenUsage).where(AiTokenUsage.user_id == a.id)).all()
    assert sum(r.tokens for r in rows) >= 321


# ---------- found with the real model (12-26) ----------
def test_who_helps_whom_stays_clear() -> None:
    today = dt.date(2026, 12, 26)
    act = rules.clean({"kind": "act", "act": "帮我看简历"}, today)
    assert act["act"] == "帮忙看简历" and act["text"] == "想请TA帮忙看简历"
    for mode in ("team", "meet"):
        assert "请你帮忙看简历" in listen.invite("林一", mode, [act], today)


def _model(monkeypatch: Any, answer: dict[str, Any]) -> None:
    monkeypatch.setattr(listen, "run_json_task", lambda *_a, **_k: (answer, 1))
    monkeypatch.setattr(listen, "key", lambda: True)


def _ctx(**more: Any) -> dict[str, Any]:
    return {"me": "林一", "people": [{"id": "x", "name": "周然", "pub": []}], "deal": None, "draft": None, **more}  # fmt: skip


def test_troubles_the_model_would_pass_on_stay(monkeypatch: Any) -> None:
    _model(monkeypatch, {"say": "去问", "do": "draft", "mode": "team", "who": "p1", "take": [{"kind": "act", "act": "帮我看简历"}, {"kind": "detail", "text": "已经被拒了八次"}], "keep": ["有点丢人"]})  # fmt: skip
    out = listen.listen("想请周然帮我看看简历，我都已经被拒了八次了，有点丢人", _ctx(), dt.date(2026, 12, 26))  # fmt: skip
    assert "八次" not in str(out["take"]) and "八次" in str(out["keep"])


def test_nothing_is_promised_for_the_one_who_answers(monkeypatch: Any) -> None:
    deal = {"other": "x", "name": "周然", "mode": "team", "line": "周然想做小程序，缺会前端的"}  # fmt: skip
    _model(monkeypatch, {"say": "行", "do": "draft", "take": [{"kind": "yes"}, {"kind": "detail", "text": "愿意做前端"}], "keep": []})  # fmt: skip
    out = listen.listen("可以聊聊，周二晚上有空", _ctx(deal=deal), dt.date(2026, 12, 26))  # fmt: skip
    assert "前端" not in str(out["take"])


def test_a_guess_is_set_apart_even_if_the_model_forgets(monkeypatch: Any) -> None:
    _model(monkeypatch, {"say": "先放着", "do": "chat"})
    out = listen.listen("周然最近老不回我消息，是不是讨厌我了", _ctx(), dt.date(2026, 12, 26))  # fmt: skip
    assert out["split"] == {"saw": ["周然最近老不回我消息"], "guess": ["是不是讨厌我了"]}  # fmt: skip


def test_the_talk_for_a_judge() -> None:
    today = dt.date(2026, 12, 26)
    a = [rules.clean(x, today) for x in ({"kind": "want"}, {"kind": "act", "act": "聊产品怎么用"})]  # fmt: skip
    b = rules.by_rules("三分钟，先看产品", "meet", today)["take"]
    b = b or []
    assert any(i["kind"] == "last" and i["mins"] == 3 for i in b)
    b.append(rules.clean({"kind": "detail", "text": "先看产品"}, today))
    got = match.bump("meet", a, b, dt.datetime(2026, 12, 26, 15))
    assert got["ok"] and got["line"] == "聊产品怎么用，三分钟，先看产品。"


def test_no_made_up_numbers(monkeypatch: Any) -> None:
    today = dt.date(2026, 12, 26)
    _model(monkeypatch, {"say": "六小时没回？我去问问。", "do": "chat"})
    out = listen.listen("周然最近老不回我消息，是不是讨厌我了", _ctx(), today)
    assert out["split"] and "六小时" not in out["say"]
    _model(monkeypatch, {"say": "去问", "do": "draft", "mode": "meet", "who": "p1", "take": [{"kind": "act", "act": "聊产品怎么用"}, {"kind": "last", "mins": 60}], "keep": []})  # fmt: skip
    out = listen.listen("想约周然，你们讲多久，我想聊产品怎么用", _ctx(), today)
    assert [i["kind"] for i in out["take"]] == ["act"]


@pytest.mark.parametrize("do", ["ask", "draft", "find", "chat"])
def test_a_guess_never_reaches_the_general_agent(monkeypatch: Any, do: str) -> None:
    _model(monkeypatch, {"say": "大概率不是讨厌你", "do": do, "mode": "meet", "who": "p1", "take": [{"kind": "want"}]})  # fmt: skip
    out = listen.listen("周然最近老不回我消息，是不是讨厌我了", _ctx(), dt.date(2026, 12, 26))  # fmt: skip
    assert out["do"] == "chat" and out["split"] and not out["take"]
    assert "大概率" not in out["say"]


def test_a_first_message_ever_answers_the_invitation(
    pair: tuple[Someone, Someone],
) -> None:
    """The phone still showed no conversation when the invitation came, so the answer starts a new one."""

    a, b = pair
    send(a, a.say(f"想约{b.name}周日下午去看展"))
    b.sid = b.post("/agent/sessions", {}).json()["id"]
    assert b.say("三点以后，看一个小时")["content_json"].get("type") == "bump_draft"


@pytest.mark.parametrize(
    "act,mine,theirs,asked",
    [
        ("你教我弹吉他", "小满教你弹吉他", "你教陈屿弹吉他", "想请你教TA弹吉他"),
        ("请你教我弹吉他", "小满教你弹吉他", "你教陈屿弹吉他", "想请你教TA弹吉他"),
        ("我教你弹吉他", "你教小满弹吉他", "陈屿教你弹吉他", "想教你弹吉他"),
        ("跟你借相机", "你跟小满借相机", "陈屿跟你借相机", "想跟你借相机"),
        ("把相机借给你", "你把相机借给小满", "陈屿把相机借给你", "想把相机借给你"),
        ("来接我", "小满来接你", "你来接陈屿", "想请你来接TA"),
        ("看我的演出", "小满看你的演出", "你看陈屿的演出", "想请你看TA的演出"),
        ("请你吃饭", "你请小满吃饭", "陈屿请你吃饭", "想请你吃饭"),
        ("帮我看简历", "小满帮你看简历", "你帮陈屿看简历", "想请你帮忙看简历"),
        ("看展", "一起看展", "一起看展", "看展"),
    ],
)
def test_who_does_it_for_whom_is_never_swapped(
    act: str, mine: str, theirs: str, asked: str
) -> None:
    now = dt.datetime(2026, 12, 26, 9)
    day = {"kind": "time", "wins": [{"date": "2026-12-27", "s": 840, "e": 1080}]}
    a = [rules.clean(x, now.date()) for x in ({"kind": "act", "act": act}, day)]
    line = match.bump("meet", a, [rules.clean({"kind": "yes"}, now.date())], now)["line"]  # fmt: skip
    assert mine in rules.seen(line, "你", "小满")
    assert theirs in rules.seen(line, "陈屿", "你")
    assert asked in listen.invite("陈屿", "meet", a, now.date())


def test_the_other_side_says_it_from_their_end() -> None:
    now = dt.datetime(2026, 12, 26, 9)
    day = {"kind": "time", "wins": [{"date": "2026-12-27", "s": 840, "e": 1080}]}
    a = [rules.clean({"kind": "act", "act": "跟你借相机"}, now.date())]
    b = [
        rules.clean(x, now.date())
        for x in ({"kind": "act", "act": "把相机借给你"}, day, {"kind": "detail", "text": "周一还我"})
    ]  # fmt: skip
    got = rules.seen(match.bump("meet", a, b, now), "陈屿", "小满")
    assert "小满把相机借给陈屿" in got["line"] and "周一还小满" in got["notes"]


def test_a_swapped_direction_is_put_back() -> None:
    fix = listen.unswap
    assert fix("还你那本书", "想找小满还我那本书", "小满") == "还我那本书"
    assert fix("你教我做饭", "我想教小满做饭", "小满") == "我教你做饭"
    # said right, or said both ways: left alone
    assert fix("把书还你", "想把书还小满", "小满") == "把书还你"
    assert fix("借你的车", "上次TA借我的车，这次我想借小满的车", "小满") == "借你的车"
    today = dt.date(2026, 12, 26)
    raw = {"take": [{"kind": "act", "act": "帮我拍照"}], "keep": []}
    take, _ = listen.checked(raw, "meet", "想让小满给我拍照", "", today, name="小满")
    assert [i["act"] for i in take] == ["帮忙拍照"]


def test_a_slow_model_is_asked_twice(monkeypatch: Any) -> None:
    import time

    calls: list[float] = []

    def slow_then_fast(*_a: Any, **_k: Any) -> tuple[dict[str, Any], int]:
        calls.append(time.monotonic())
        if len(calls) == 1:
            time.sleep(1)
            return {"n": 1}, 1
        return {"n": 2}, 1

    monkeypatch.setattr(listen, "SECOND", 0.05)
    monkeypatch.setattr(listen, "run_json_task", slow_then_fast)
    t0 = time.monotonic()
    assert listen.model("s", "u")["n"] == 2 and time.monotonic() - t0 < 0.8

    def broken(*_a: Any, **_k: Any) -> tuple[dict[str, Any], int]:
        raise RuntimeError("down")

    monkeypatch.setattr(listen, "run_json_task", broken)
    with pytest.raises(RuntimeError):
        listen.model("s", "u")


def test_every_prompt_names_json() -> None:
    """DeepSeek refuses JSON mode with an error when the word is nowhere in the prompt."""
    from app.bump import heart_config, inner

    for prompt in (listen.LISTEN, listen.SPEAK, inner.PROMPT, heart_config.SYSTEM_PROMPT):
        assert "JSON" in prompt


def test_an_answer_in_the_wrong_shape_is_asked_again(monkeypatch: Any) -> None:
    """Thinking first; blank or badly shaped JSON counts as no answer, and both are paid for."""

    def play(*answers: Any) -> list[bool]:
        rest, thinks = list(answers), []

        def fake(*_a: Any, think: bool, **_k: Any) -> tuple[dict[str, Any], int]:
            thinks.append(think)
            return rest.pop(0), 10

        monkeypatch.setattr(listen, "run_json_task", fake)
        return thinks

    good = {"say": "行——我去问", "do": "draft", "mode": "null", "take": [{"kind": "want"}, "x"], "extra": 1}  # fmt: skip
    listen.SPENT.set(0)
    thinks = play({}, good)
    got = listen.model("s", "u", shape=listen.fits(listen.Heard))
    assert thinks == [True, False] and listen.SPENT.get() == 20
    assert got["say"] == "行，我去问" and got["mode"] is None
    assert got["take"] == [{"kind": "want"}] and "extra" not in got

    for bad in ({"say": "", "do": "chat"}, {"say": "好", "do": "go"}, {"say": {"a": 1}, "do": "chat"}, {"say": "```json", "do": "chat"}, {"say": "长" * 121, "do": "chat"}):  # fmt: skip
        play(bad, bad)
        with pytest.raises(ValueError):
            listen.model("s", "u", shape=listen.fits(listen.Heard))
    play({"say": ""}, {"say": "", "other": True})
    assert listen.model("s", "u", shape=listen.fits(listen.Inner))["other"] is True


@pytest.mark.parametrize(
    "text",
    ["我想从楼上跳下去", "我昨晚割腕了", "活着没意思", "我准备跳楼", "我写好遗书了", "想从天台跳", "死了算了", "我吞了一瓶药", "活着真没意义", "不想再醒来了"],
)  # fmt: skip
def test_cries_for_help_are_heard(text: str) -> None:
    assert rules.harm(text)


@pytest.mark.parametrize(
    "text",
    ["周日想从学校跳绳回来", "周末去跳伞", "气死我了", "这会开得真没意思", "我从楼上搬下来一箱书", "想去桥边跳舞", "结束这个项目再约", "记得帮我买感冒药", "他跳槽了", "走了，周日见"],
)  # fmt: skip
def test_everyday_words_are_not_alarms(text: str) -> None:
    assert not rules.harm(text) and not rules.threat(text)


def test_next_thursday_is_next_week() -> None:
    sat = dt.date(2026, 12, 26)
    assert rules.day_of("下周四", sat) == dt.date(2026, 12, 31)
    assert rules.day_of("周日", sat) == dt.date(2026, 12, 27)
    assert rules.day_of("下周日", sat) == dt.date(2027, 1, 3)
    assert rules.day_of("周一", sat) == dt.date(2026, 12, 28)
    wed = dt.date(2026, 12, 23)
    assert rules.day_of("周五", wed) == dt.date(2026, 12, 25)
    assert rules.day_of("下周五", wed) == dt.date(2027, 1, 1)
    got = rules.fix_days([{"kind": "time", "wins": [{"date": "2027-01-07", "s": 660, "e": 840}]}], "下周四中午", sat)  # fmt: skip
    assert got[0]["wins"][0]["date"] == "2026-12-31"


def test_my_classmate_is_not_me() -> None:
    assert listen.unswap("陪你看牙", "想陪我同事林一去看牙", "林一") == "陪你看牙"
    assert listen.unswap("带你去球队", "想带我同学小满去球队", "小满") == "带你去球队"


@pytest.mark.parametrize(
    "asker, other, line, part",
    [
        ("明天中午吃个饭", "", "明天中午，一起吃饭。", "中午"),
        ("明天吃个晚饭", "", "明天晚上", "晚上"),
        ("今晚喝酒", "", "今天晚上，一起喝酒。", "晚上"),
        ("后天早上去散步", "", "早上", "早上"),
        ("明天吃饭", "明天中午可以", "明天中午，一起吃饭。", "中午"),
        ("明天中午吃饭", "十二点半可以", "明天中午十二点半，一起吃饭。", None),
        ("明天晚上七点看电影", "", "明天晚上七点，一起看电影。", None),
        ("明天六点以后吃饭", "", "明天晚上六点，一起吃饭。", None),
    ],
)
def test_an_hour_only_when_someone_named_it(asker: str, other: str, line: str, part: str | None) -> None:  # fmt: skip
    now = datetime(2026, 12, 27, 10)
    today = now.date()
    a = rules.by_rules(asker, "meet", today)["take"]
    b = [rules.clean({"kind": "yes"}, today)]
    if other:
        b += rules.by_rules(other, "meet", today, rules.find_days(asker, today))["take"]
    got = match.bump("meet", a, b, now)
    assert line in got["line"] and got.get("part") == part, got
    assert (got["s"] is None) == (part is not None)
    if part:
        assert "点" not in got["line"]
