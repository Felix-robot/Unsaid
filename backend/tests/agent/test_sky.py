"""主界面：说一句，事情自己往下走。"""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, utc_now
from app.bump import calendar
from app.bump.models import AgentBump, CalendarItem
from app.bump.service import now_cn
from app.messaging.models import DirectMessage
from tests.agent.test_bump import API, DAY, Someone


class Sky(Someone):
    def say(self, text: str, to: Any = None) -> dict[str, Any]:
        context: dict[str, Any] = {"match_after_publish": True, "sky": True}
        if to:
            context["to"] = str(to)
        done = self.post(
            f"/agent/sessions/{self.sid}/runs",
            {
                "message": {"client_message_id": str(uuid.uuid4()), "content": text},
                "client_context": context,
            },
        )
        assert done.status_code == 202, done.text
        return self.last()

    def sky(self) -> dict[str, Any]:
        return self.get("/sky")

    def ok(self, path: str, body: Any = None) -> dict[str, Any]:
        done = self.post(path, body)
        assert done.status_code == 200, done.text
        return done.json()


@pytest.fixture
def two(client: TestClient, db: Session) -> tuple[Sky, Sky]:
    a = Sky(client, db, "林一" + uuid.uuid4().hex[:3])
    b = Sky(client, db, "周然" + uuid.uuid4().hex[:3])
    a.follow(b)
    return a, b


def asked(a: Sky, text: str) -> dict[str, Any]:
    card = a.say(text)
    assert card["content_json"]["waits"] and not card["content_json"].get("lacks"), card
    return a.ok(f"/sky/{card['id']}:go")


def test_one_sentence_and_two_yeses(two: tuple[Sky, Sky], db: Session) -> None:
    a, b = two
    asked(a, f"想约{b.name}{DAY}下午去看展，其实我有点想她，别说")
    kept = a.sky()
    assert any("想她" in x["t"] for x in kept["lamps"])
    # signed, and nothing of what stayed behind
    first = b.sky()
    move = first["moves"][0]
    assert not move["veiled"] and move["needs_me"] and "想她" not in str(first)
    assert move["peer"]["name"] == a.name and "看展" in move["plan"]
    done = b.ok(f"/bumps/{move['id']}:accept", {"plan": move["plan"]})
    # the asker said when and what: nobody asks them again
    assert done["status"] == "AGREED"
    assert a.sky()["moves"][0]["status"] == "AGREED"
    assert next(p for p in a.sky()["people"] if p["id"] == str(b.id))["line"]
    db.expire_all()
    words = db.exec(select(DirectMessage).where(col(DirectMessage.content).contains("看展"))).all()  # fmt: skip
    assert words


def test_their_tiro_steers_around_their_calendar(two: tuple[Sky, Sky], db: Session) -> None:  # fmt: skip
    from app.bump import calendar, rules
    from app.bump import service as S

    a, b = two
    day = rules.find_days(DAY, S.now_cn().date())[0].isoformat()
    calendar.add(db, b.id, "牙医", day, 15 * 60)
    db.commit()
    bump = asked(a, f"想约{b.name}{DAY}下午去喝咖啡")
    seen = b.sky()["moves"][0]
    assert "下午三点" not in seen["plan"], seen
    assert "牙医" not in str(a.sky()) and "不行" not in str(a.sky())
    row = db.get(AgentBump, uuid.UUID(bump["id"]))
    assert row and [i["kind"] for i in row.recipient_items] == ["block"]


def test_no_time_named_goes_back_for_a_nod(two: tuple[Sky, Sky]) -> None:
    a, b = two
    asked(a, f"想约{b.name}去看展")
    move = b.sky()["moves"][0]
    done = b.ok(f"/bumps/{move['id']}:accept", {"plan": move["plan"]})
    assert done["status"] == "SLIP" and done["nod"]["me"]
    mine = a.sky()["moves"][0]
    assert mine["needs_me"]
    assert a.ok(f"/bumps/{mine['id']}:nod")["status"] == "AGREED"


def test_changed_plan_is_not_a_nod(two: tuple[Sky, Sky]) -> None:
    a, b = two
    asked(a, f"想约{b.name}{DAY}下午去看展")
    mid = b.sky()["moves"][0]["id"]
    assert b.ok(f"/bumps/{mid}:accept", {"plan": "别的一句"})["status"] == "SLIP"


@pytest.mark.parametrize(
    "text",
    [
        "是不是烦我了",
        "其实挺喜欢TA的",
        "昨天其实很开心",
        "今天有点累",
        "想见TA又怕打扰",
    ],
)
def test_what_is_on_my_mind_becomes_a_lamp(two: tuple[Sky, Sky], text: str) -> None:
    a, b = two
    got = a.say(text)
    assert got["content"] and got["content_json"]["type"] == "lamp", got
    now = a.sky()
    assert now["lamps"] and not now["hand"]
    assert b.sky()["moves"] == []
    lamp = now["lamps"][0]
    a.ok(f"/sky/lamps/{lamp['m']}/{lamp['i']}:out")
    assert lamp["id"] not in [x["id"] for x in a.sky()["lamps"]]


def test_a_doubt_waits_in_the_hand(two: tuple[Sky, Sky]) -> None:
    a, b = two
    card = a.say(f"想约{b.name}{DAY}下午去看展，又怕打扰")
    assert not card["content_json"].get("go_at"), card
    assert card["content_json"]["waits"] == "unsure"
    assert b.sky()["moves"] == []
    a.ok(f"/sky/{card['id']}:go")
    assert not b.sky()["moves"][0]["veiled"]


def test_nothing_to_say_yet(two: tuple[Sky, Sky]) -> None:
    a, b = two
    card = a.say(f"想约{b.name}")
    assert card["content"] and card["content_json"]["need"] == str(b.id), card
    assert a.sky()["hand"] == []


def test_held_back_in_time(two: tuple[Sky, Sky]) -> None:
    a, b = two
    card = a.say(f"想约{b.name}{DAY}下午去看展")
    a.ok(f"/sky/{card['id']}:hold")
    assert a.post(f"/sky/{card['id']}:go").status_code == 409
    assert b.sky()["moves"] == [] and a.sky()["hand"] == []
    # nor can someone else push it
    other = a.say(f"想约{b.name}{DAY}下午去看电影")
    assert b.post(f"/sky/{other['id']}:go").status_code == 404


def test_nothing_leaves_by_itself(two: tuple[Sky, Sky], db: Session) -> None:
    a, b = two
    card = a.say(f"想约{b.name}{DAY}下午去看展")
    assert (
        card["content_json"]["waits"] == "plan" and "go_at" not in card["content_json"]
    )
    row = db.get(AgentMessage, uuid.UUID(card["id"]))
    assert row
    row.created_at = utc_now() - timedelta(minutes=5)
    db.add(row)
    db.commit()
    from app.worker import _ask_around

    _ask_around()
    assert b.sky()["moves"] == [] and a.sky()["hand"][0]["m"] == card["id"]


def test_someone_picked_on_the_screen(two: tuple[Sky, Sky]) -> None:
    a, b = two
    card = a.say(f"{DAY}下午一起看展", to=b.id)["content_json"]
    assert card["type"] == "bump_draft" and card["who"] == str(b.id)
    # a feeling said while someone is picked is still only a lamp
    lamp = a.say("其实挺喜欢TA的", to=b.id)["content_json"]
    assert lamp["type"] == "lamp" and lamp["who"] == str(b.id)


def test_a_question_goes_to_the_agent(two: tuple[Sky, Sky]) -> None:
    a, _ = two
    got = a.say("华科的邮编是多少？")
    assert (got["content_json"] or {}).get("type") != "lamp"
    assert got["content"]


def test_calendar_item_all_day_does_not_block_the_question(two: tuple[Sky, Sky], db: Session) -> None:  # fmt: skip
    from app.bump import rules
    from app.bump import service as S

    a, b = two
    day = rules.find_days(DAY, S.now_cn().date())[0].isoformat()
    db.add(CalendarItem(owner_id=b.id, title="出差", date=day))
    db.commit()
    asked(a, f"想约{b.name}{DAY}下午去看展")
    b.ok(f"/bumps/{b.sky()['moves'][0]['id']}:accept")
    move = b.sky()["moves"][0]
    assert "出差" in (move["busy"] or "")
    assert API


def _planned(monkeypatch: pytest.MonkeyPatch, **out: Any) -> list[str]:
    from app.bump import listen as L

    asked: list[str] = []

    def model(system: str, user: str, *_: Any, shape: Any = None, **__: Any) -> Any:
        if "好答应也好拒绝" not in system:
            raise TimeoutError
        asked.append(user)
        return shape({"open": "有件事想请你搭把手，不占多少时间。", **out})

    monkeypatch.setattr(L, "model", model)
    return asked


def test_ask_for_me_uses_the_talk(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    asked = _planned(
        monkeypatch, act="帮我看简历", mins=15, detail="只看项目经历那一段", keep=["怕他觉得我麻烦"],
    )  # fmt: skip
    a.say(f"我的简历项目经历写得很乱，{b.name}做过招聘")
    a.say("怕他觉得我麻烦")
    card = a.say("帮我问问他吧")
    cj = card["content_json"]
    assert cj["type"] == "bump_draft" and cj["who"] == str(b.id), card
    assert "项目经历写得很乱" in asked[0]
    # it waits, and says which parts are Tiro's idea
    assert cj["waits"] == "plan" and not cj.get("go_at")
    assert cj["by"][1:] == ["tiro", "tiro"]
    hand = a.sky()["hand"][0]
    assert len(hand["take"]) == len(hand["by"]) == 3 and hand["keep"]
    a.ok(f"/sky/{card['id']}:go")
    seen = b.sky()
    move = seen["moves"][0]
    # signed; the owner's own words stay with the owner
    assert a.name in move["line"] and cj["open"] not in str(seen) and not move["veiled"]
    assert a.sky()["moves"][0]["line"] == cj["open"]
    assert move["peer"]["name"] == a.name and "麻烦" not in str(seen)


def test_what_was_to_stay_cannot_be_in_the_plan(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _planned(monkeypatch, act="帮我看简历", mins=10, detail="怕他觉得我麻烦", keep=["怕他觉得我麻烦"])  # fmt: skip
    a.say(f"简历想给{b.name}看，怕他觉得我麻烦")
    cj = a.say("帮我问问他")["content_json"] or {}
    assert cj.get("type") != "bump_draft" and a.sky()["hand"] == [], cj


def test_ask_for_me_without_a_name(two: tuple[Sky, Sky]) -> None:
    a, _ = two
    a.say("简历写得很乱")
    assert "想问谁" in a.say("帮我问问他")["content"]


def test_ordinary_talk_is_answered(two: tuple[Sky, Sky]) -> None:
    a, b = two
    for text in ("简历的项目经历写得很乱", f"昨天{b.name}请我吃了饭"):
        got = a.say(text)
        assert got["content"].strip(), got
    assert b.sky()["moves"] == []


def test_ask_for_me_keeps_the_time_i_said(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _planned(monkeypatch, act="讲格林公式", mins=30, detail="只讲一道例题", keep=[])
    a.say(f"格林公式一直没懂，{b.name}学得好")
    card = a.say(f"帮我问问他{DAY}下午行不行")["content_json"]
    assert card["waits"] == "plan" and card["take"][-1]["kind"] == "time", card
    assert card["by"][-1] == "me" and card["take"][2]["text"].startswith("大概")
    # changed in words: it still waits for its owner
    again = a.say("改成一起看笔记")["content_json"]
    assert not again.get("go_at"), again


def test_the_whole_way_from_a_question_to_a_request(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, db: Session) -> None:  # fmt: skip
    from app.bump import service as S

    a, b = two
    a.say("明天路演我讲三分钟，老是超时，怎么改？")
    wish = a.say(f"其实想让{b.name}听我讲一遍，他上次讲得特别好，又怕麻烦他")
    assert wish["content_json"]["type"] == "lamp" and wish["content"], wish
    _planned(monkeypatch, act=f"帮我请{b.name}听一遍路演", mins=5, detail="只听哪里拖时间", keep=["他上次讲得特别好，又怕麻烦他"])  # fmt: skip
    card = a.say("那你帮我问问他")
    cj = card["content_json"]
    assert cj["waits"] == "plan" and b.name not in str(cj["take"]), cj
    kept = str(cj["keep"])
    assert "怕麻烦他" in kept and "讲得特别好" in kept
    assert "怕麻烦他" in str(a.sky()["hand"][0]["keep"][0]) and "听我讲" not in kept
    a.ok(f"/sky/{card['id']}:go")
    move = b.sky()["moves"][0]
    # needed for tomorrow: a time that still helps, not "now"
    assert move["plan"] and "前结束" not in move["plan"], move
    db.expire_all()
    row = db.get(AgentBump, uuid.UUID(move["id"]))
    assert row and row.recipient_items[0]["wins"][0]["date"] <= str(S.now_cn().date() + timedelta(days=1))  # fmt: skip


@pytest.mark.parametrize("text", ["你觉得人为什么会孤独", "你会不会把我说的告诉别人"])
def test_questions_for_tiro_are_not_kept_as_lamps(two: tuple[Sky, Sky], text: str) -> None:  # fmt: skip
    got = two[0].say(text)
    assert (got["content_json"] or {}).get("type") != "lamp" and got["content"], got


def test_how_long_it_takes_is_told(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _planned(
        monkeypatch, act="听我讲一遍路演", mins=10, detail="听我说哪句可以删", keep=[]
    )
    a.say(f"路演老是超时，{b.name}讲得好")
    card = a.say("帮我问问他")
    assert "可以删" not in str(card["content_json"]["take"])
    a.ok(f"/sky/{card['id']}:go")
    assert "讲一遍路演" in b.sky()["moves"][0]["line"]
    assert "大概十分钟" in str(card["content_json"]["take"])


def _model(monkeypatch: pytest.MonkeyPatch, **by: Any) -> list[str]:
    """judge / say / offer / plan: what the model answers to each prompt."""
    from app.bump import listen as L

    keys = {"judge": "do 只能是四种", "plan": "好答应也好拒绝"}
    used: list[str] = []

    def model(system: str, _user: str, *_: Any, shape: Any = None, **__: Any) -> Any:
        kind = next((k for k, v in keys.items() if v in system), "say")
        used.append(kind)
        if kind not in by:
            raise TimeoutError
        return shape(by[kind])

    monkeypatch.setattr(L, "model", model)
    return used


PLAN = {"act": "听我讲一遍路演", "mins": 10, "detail": "", "keep": [], "open": "我那段开场老卡住，想讲一遍给你听，十分钟就够。"}  # fmt: skip


def _heard(b: Sky, **more: bool) -> dict[str, Any]:
    marks = {"lasts": True, "theirs": True, "changes": True, "fact": True, **more}
    return {"do": "listen", "who": b.name, "say": "周末就要用了。", **marks}


def test_an_offer_is_only_a_question(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    text = f"{b.name}借我的相机三周了还没还，周末我要用"
    _model(monkeypatch, judge=_heard(b, fact=False), plan=PLAN)
    assert "offer" not in a.say(text)["content_json"]
    # they want to leave it for now: no pushing
    _model(monkeypatch, judge=_heard(b), plan=PLAN)
    assert (
        "offer"
        not in a.say(f"想让{b.name}听我讲一遍，还是先别了，怕麻烦他")["content_json"]
    )
    used = _model(monkeypatch, judge=_heard(b), plan=PLAN)
    got = a.say(text + "。")
    assert got["content"] and got["content_json"]["offer"] is True, got
    assert "plan" not in used and a.sky()["hand"] == [] and b.sky()["moves"] == []
    # once in a talk
    assert "offer" not in a.say(text + "！")["content_json"]
    # nobody else can tap it; tapped, it is a draft that waits
    assert b.post(f"/sky/{got['id']}:plan").status_code == 404
    made = a.ok(f"/sky/{got['id']}:plan")
    hand = a.sky()["hand"][0]
    assert hand["m"] == made["id"] and hand["waits"] == "plan" and hand["who"] == str(b.id)  # fmt: skip
    assert b.sky()["moves"] == []
    assert a.post(f"/sky/{got['id']}:plan").status_code == 409
    # one lamp for each time, whole
    assert a.sky()["lamps"][0]["t"] == text + "！" and a.sky()["lamps"][0]["at"]


def test_a_failed_draft_can_be_tapped_again(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge=_heard(b))
    got = a.say(f"{b.name}借我的相机三周了还没还，周末我要用")
    assert a.post(f"/sky/{got['id']}:plan").status_code == 503
    _model(monkeypatch, plan=PLAN)
    a.ok(f"/sky/{got['id']}:plan")


def test_told_to_only_listen(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    used = _model(monkeypatch, judge=_heard(b), plan=PLAN)  # fmt: skip
    assert (
        a.say(f"别分析，听我说，{b.name}又放我鸽子")["content"] == "好，你说，我听着。"
    )
    assert used == []
    got = a.say(f"{b.name}上次借的相机也没还，难受")
    assert "offer" not in got["content_json"] and a.sky()["hand"] == []


def test_only_listening_lasts_until_a_real_question(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    from app.bump import listen as L

    a, b = two
    seen: list[tuple[str, str]] = []
    judged = {"do": "listen", "who": "", "say": "怎么会这样？"}

    def model(system: str, user: str, *_: Any, shape: Any = None, **__: Any) -> Any:
        kind = "judge" if "do 只能是四种" in system else "say"
        seen.append((kind, user))
        return shape(judged if kind == "judge" else {"say": "嗯，听着呢。"})

    monkeypatch.setattr(L, "model", model)
    a.say(f"别分析，听我说，{b.name}又放我鸽子")
    for _ in range(6):  # far enough back to be out of the last turns
        got = a.say("烦死了")
        assert got["content"] == "嗯，听着呢。" and got["content_json"]["quiet"]
    assert {k for k, _ in seen} == {"say"} and all("别分析" in u for _, u in seen)
    # sounds like a question, is not one
    assert a.say(f"{b.name}怎么老这样？")["content"] == "嗯，听着呢。"
    # nor does Tiro ask, whatever the model says
    asking = lambda s, _u, *_a, shape, **_k: shape(  # noqa: E731
        judged if "do 只能是四种" in s else {"say": "你们是谁先提的约？"}
    )
    monkeypatch.setattr(L, "model", asking)
    assert a.say("烦")["content"] == "嗯，你接着说，我听着。"
    monkeypatch.setattr(L, "model", model)
    # a real one
    judged = {"do": "answer", "who": "", "say": ""}
    got = a.say("那我该怎么办？")
    assert not (got["content_json"] or {}).get("quiet") and got["content"]
    seen.clear()
    assert not (a.say("烦死了")["content_json"] or {}).get("quiet")


def test_told_to_listen_then_asked_to_go(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(
        monkeypatch,
        judge={"do": "ask", "who": b.name, "say": ""},
        plan={**PLAN, "act": "把相机还我", "mins": None, "open": "相机什么时候还我？"},
    )
    a.say(f"别分析，听我说，{b.name}借我的相机还没还")
    cj = a.say(f"算了，你去问{b.name}什么时候还")["content_json"]
    assert cj["type"] == "bump_draft" and b.sky()["moves"] == [], cj


def test_a_thing_that_takes_no_time(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge=_heard(b), plan={**PLAN, "act": "把相机还给我", "mins": None, "detail": "周末前给就行", "open": "你上次借走的相机，周末前还我就行。"})  # fmt: skip
    got = a.say(f"{b.name}借我的相机三周了还没还，周末我要用")
    made = a.ok(f"/sky/{got['id']}:plan")
    hand = a.sky()["hand"][0]
    assert hand["m"] == made["id"] and not any("大概" in t for t in hand["take"]), hand
    a.ok(f"/sky/{made['id']}:go")
    move = b.sky()["moves"][0]
    assert "大概" not in str(move) and "相机" in str(move)
    # no hour is made up for it, and one yes each is enough
    assert "相机" in move["plan"] and "点" not in move["plan"], move
    done = b.ok(f"/bumps/{move['id']}:accept", {"plan": move["plan"]})
    assert done["status"] == "AGREED", done
    mine = a.sky()["moves"][0]
    assert mine["status"] == "AGREED" and "相机" in str(mine["result"]), mine


def test_just_do_it_still_waits_for_me(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan=PLAN)
    a.say(f"明天路演老超时，{b.name}讲得好")
    cj = a.say("别问我了，直接去问他")["content_json"]
    assert cj["waits"] == "plan" and b.sky()["moves"] == []


def test_the_missing_piece(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan={"lack": "找TA做什么？"})
    assert a.say(f"帮我找一下{b.name}")["content"]
    _model(monkeypatch, plan=PLAN)
    cj = a.say("听我讲一遍路演")["content_json"]
    assert cj["type"] == "bump_draft" and cj["who"] == str(b.id), cj


def test_not_sure_means_nobody_is_contacted(two: tuple[Sky, Sky]) -> None:
    a, b = two
    got = a.say(f"{b.name}说他周末要搬家")
    assert (got["content_json"] or {}).get("type") != "bump_draft" and got["content"]
    assert a.sky()["hand"] == [] and b.sky()["moves"] == []


@pytest.mark.parametrize(
    ("act", "fits"),
    [("问海报改好没有", False), ("帮我问问海报", False), ("问我几个面试问题", True)],
)
def test_a_request_speaks_to_them(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, act: str, fits: bool) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge=_heard(b), plan={**PLAN, "act": act, "mins": None})
    got = a.say(f"{b.name}说好的海报还没给我，周四要印")
    done = a.post(f"/sky/{got['id']}:plan")
    assert done.status_code == (200 if fits else 503), done.text


def test_without_a_name_only_when_told(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan={**PLAN, "hide": True, "detail": "先别说是我", "open": "有个你认识的人想讲一遍给你听。"})  # fmt: skip
    a.say(f"{b.name}上次说可以听我讲一遍")
    a.say("那你帮我问问他，先别说是我")
    hand = a.sky()["hand"][0]
    assert hand["hide"] and "别说" not in str(hand["take"]), hand
    # nor may it slip in when they change the words
    bad = a.post(f"/sky/{hand['m']}:go", {"open": f"我是{a.name}，想讲给你听"})
    assert bad.status_code == 422
    a.ok(f"/sky/{hand['m']}:go")
    seen = b.sky()["moves"][0]
    assert seen["veiled"] and a.name not in str(seen) and str(a.id) not in str(seen)
    b.ok(f"/bumps/{seen['id']}:accept")
    assert b.sky()["moves"][0]["peer"]["name"] == a.name


def test_told_not_to_name_me_and_the_model_forgets(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(
        monkeypatch, plan={**PLAN, "act": "一起看展", "open": "一起看展吧。"}
    )  # hide missing
    a.say(f"{b.name}上次说可以听我讲一遍")
    a.say(f"帮我约他{DAY}下午看展，先别说是我")
    hand = a.sky()["hand"][0]
    assert hand["hide"], hand
    a.ok(f"/sky/{hand['m']}:go")
    assert b.sky()["moves"][0]["veiled"]


def test_the_words_are_what_i_saw_or_changed(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan={**PLAN, "give": "改完的版本发你看"})
    a.say(f"{b.name}上次说可以听我讲一遍")
    a.say(f"那你帮我问问他{DAY}下午行不行")
    hand = a.sky()["hand"][0]
    assert hand["open"] == PLAN["open"] and hand["give"] == "改完的版本发你看"
    assert a.post(f"/sky/{hand['m']}:go", {"open": "长" * 201}).status_code == 422
    a.ok(f"/sky/{hand['m']}:go", {"open": "周三晚上听我讲一遍？", "give": True})
    move = b.sky()["moves"][0]
    assert "周三晚上听我讲一遍？" in a.sky()["moves"][0][
        "line"
    ] and "周三晚上听我" not in str(move)
    # changed the day in the words: that is the day
    assert "周三晚上" in move["plan"], move


def test_what_stays_is_not_in_the_words(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan={**PLAN, "keep": ["我怕他觉得我可怜他"], "open": "我怕你觉得我可怜你，一起吃饭吧，怕他觉得我可怜他"})  # fmt: skip
    a.say(f"我怕他觉得我可怜他，{b.name}考砸了")
    got = a.say("那你帮我问问他")
    assert (got["content_json"] or {}).get("type") != "bump_draft" and got["content"]


def test_asks_what_it_has_to_know_twice_at_most(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    lack = {**PLAN, "lack": "你自己先练过几遍了，卡在哪？"}
    _model(monkeypatch, plan=lack)
    a.say(f"路演老超时，{b.name}讲得好，听我讲一遍就行")
    a.say(f"帮我约他{DAY}下午")
    first = a.sky()
    assert first["hand"] == []
    got = a.say("练了三遍，每次卡在开头")
    assert got["content"] == lack["lack"], got
    got = a.say("就是开头第一句不顺")
    cj = got["content_json"]
    assert cj["type"] == "bump_draft" and cj["open"] == PLAN["open"], cj
    # the day was said before the questions
    assert any(i["kind"] == "time" for i in cj["take"]), cj


def test_after_a_question_i_can_let_it_go(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan={**PLAN, "lack": "你们是什么关系？"})
    a.say(f"帮我约{b.name}")
    assert a.say("算了，先不问")["content"] and a.sky()["hand"] == []


def _memories(a: Sky, db: Session, text: str) -> uuid.UUID:
    from app.agent.models import MemoryItem

    row = MemoryItem(owner_id=a.id, memory_type="RELATIONSHIP", content={"text": text}, source_type="USER_EXPLICIT")  # fmt: skip
    db.add(row)
    db.commit()
    return row.id


def test_what_is_known_helps_me_and_never_travels(two: tuple[Sky, Sky], db: Session, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    from app.agent.models import AgentPreference
    from app.agent.set_aside import set_aside
    from app.bump import listen as L

    a, b = two
    seen: dict[str, str] = {}

    def model(system: str, user: str, *_: Any, shape: Any = None, **__: Any) -> Any:
        kind = "judge" if "do 只能是四种" in system else "plan" if "好答应也好拒绝" in system else "say"  # fmt: skip
        seen[kind] = system + user
        if kind == "plan":
            return shape(PLAN)
        return shape({"do": "listen", "who": "", "say": "你们分手后还见吗。"})

    monkeypatch.setattr(L, "model", model)
    kept = _memories(a, db, f"{b.name}是我前任")
    _memories(a, db, "我不吃香菜")
    a.say(f"有点怕打扰{b.name}")
    assert "是我前任" in seen["judge"] and "香菜" not in seen["judge"]
    a.say("那你帮我问问他能不能听我讲一遍")
    assert "有点怕打扰" in seen["plan"]
    assert "前任" not in seen["plan"] and "分手" not in seen["plan"]
    # left out for now, or altogether
    set_aside(db, kept, True)
    a.say(f"有点怕打扰{b.name}。")
    assert "前任" not in seen["judge"]
    set_aside(db, kept, False)
    row = db.get(AgentPreference, a.id) or AgentPreference(owner_id=a.id)
    row.use_memory = False
    db.add(row)
    db.commit()
    a.say(f"有点怕打扰{b.name}！")
    assert "前任" not in seen["judge"]


@pytest.mark.parametrize(
    ("answer", "kept"), [("在一起两年了", True), ("说不清", False), ("大学室友", True)]
)
def test_who_they_are_to_me_waits_for_my_yes(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, answer: str, kept: bool) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge={"do": "listen", "who": b.name, "say": "你们现在是什么关系？"})  # fmt: skip
    a.say(f"{b.name}昨天没回我")
    _model(monkeypatch, judge={"do": "listen", "who": b.name, "say": "嗯，那慢慢说。"})
    got = a.say(answer)
    assert got["content"] == "嗯，那慢慢说。" and a.sky()["hand"] == [], got
    texts = [p["content"].get("text") for p in a.get("/agent/memory-proposals")]
    assert (f"我和{b.name}的关系：{answer}" in texts) is kept, texts
    assert answer not in str(a.get("/agent/memories"))


@pytest.mark.parametrize("them", ["TA", "他", "ta "])
def test_them_is_the_one_we_spoke_of(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, them: str) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge={"do": "listen", "who": b.name, "say": "嗯，慢慢说。"})
    a.say(f"有点想{b.name}，又怕打扰")
    cj = a.say(f"那你帮我问问{them}要不要{DAY}下午一起看展")["content_json"]
    assert cj["type"] == "bump_draft" and cj["who"] == str(b.id), cj
    assert b.sky()["moves"] == []


def test_only_to_meet_is_enough_and_carries_the_name(two: tuple[Sky, Sky]) -> None:
    a, b = two
    got = a.say(f"帮我问问{b.name}要不要见一面")
    cj = got["content_json"]
    assert not cj.get("lacks") and cj["waits"] == "plan", cj
    a.ok(f"/sky/{got['id']}:go")
    move = b.sky()["moves"][0]
    assert not move["veiled"] and a.name in move["line"] and "见" in move["line"], move


@pytest.mark.parametrize(
    ("open_", "act", "fine"),
    [
        ("帮我改改简历吧，改好我买奶茶。", "帮我改简历", False),
        ("帮我改改简历吧，我来订位置。", "帮我改简历", False),
        ("我有点事，帮我改改简历吧。", "帮我改简历", False),
        ("想跟你聊聊人生的意义。", "谈谈人生意义", False),
        ("帮我改改简历吧，看完就行。", "帮我改简历", True),
    ],
)
def test_nothing_is_made_up_for_me(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, open_: str, act: str, fine: bool) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, plan={**PLAN, "open": open_, "act": act})
    a.say(f"我的简历写得很乱，{b.name}会改")
    a.say("帮我问问他能不能帮我改改简历")
    hand = a.sky()["hand"]
    assert (bool(hand) and hand[0]["open"] == open_) is fine, hand
    if fine:
        # said again: still the same one, waiting
        a.say("你帮我问问他")
        assert a.sky()["hand"][0]["m"] == hand[0]["m"]


NEED = {
    "lack": "",
    "rel": "妈妈",
    "need": "元旦回家吃饭",
    "when": "元旦",
    "avoid": [],
    "keep": [],
}


def _relayed(monkeypatch: pytest.MonkeyPatch, say: str, need: dict[str, Any] | None = None) -> list[str]:  # fmt: skip
    from app.bump import listen as L

    seen: list[str] = []

    def model(system: str, user: str, *_: Any, shape: Any = None, **__: Any) -> Any:
        if "交来一个需求" in system:
            seen.append(system + user)
            return shape(
                {"say": say.format(who=system.split("。")[1].split("的 Tiro")[0])}
            )
        if "只替" in system and need:
            return shape(need)
        raise TimeoutError

    monkeypatch.setattr(L, "model", model)
    return seen


MUM = [
    "今天又跟{}吵了一架，就因为她问我穿没穿秋裤",
    "元旦想回去吃顿饭，又怕饭桌上接着吵",
]


@pytest.mark.parametrize("need", [NEED, None, {**NEED, "need": "别再吵架"}, {}])
def test_going_home_for_new_year(two: tuple[Sky, Sky], db: Session, monkeypatch: pytest.MonkeyPatch, need: dict[str, Any] | None) -> None:  # fmt: skip
    a, b = two
    _memories(b, db, "别跟我说对不起，问我做什么菜就行")
    seen = _relayed(monkeypatch, "{who}元旦回来吃饭，你看做什么菜？", need)
    a.say(MUM[0].format(b.name))
    a.say(f"那帮我问问{b.name}，{MUM[1]}")
    # whatever the model does there is something to send, and it is only the need
    hand = a.sky()["hand"][0]
    assert hand["open"].startswith("元旦回") and "吃" in hand["open"], hand
    assert not any(w in hand["open"] for w in ("吵", "秋裤", "怕"))
    sent = a.ok(f"/sky/{hand['m']}:go")
    got = b.sky()
    move = got["moves"][0]
    assert "做什么菜" in move["told"]
    assert (
        "问我做什么菜" in seen[0]
        and "秋裤" not in seen[0]
        and "吵" not in seen[0].split("{", 1)[-1][-80:]
    )
    assert "吵" not in str(got["moves"]) and "秋裤" not in str(got["moves"])
    # New Year's Day, no hour made up, and it is she who is at home
    assert move["plan"].startswith(f"元旦，{a.name}回") and "点" not in move["plan"], (
        move
    )
    mine = str(a.sky()) + str(sent) + str(a.get(f"/agent/sessions/{a.sid}/messages"))
    assert "做什么菜" not in mine
    b.ok(f"/bumps/{move['id']}:accept", {"plan": move["plan"]})
    days = [
        i
        for i in calendar.listing(db, a.id, now_cn().date())
        if i["date"].endswith("-01-01")
    ]
    assert days and days[0]["s"] is None, days


@pytest.mark.parametrize(
    "say",
    [
        "{who}一直惦记着你，元旦想回家吃顿饭，方便吗？",
        "我元旦想回家吃顿饭，{who}说的，方便吗？",
        "妈，{who}元旦想回家吃顿饭，方便吗？",
        "{who}元旦想回家吃顿饭，怕又吵起来，方便吗？",
        "{who}明天想回家吃顿饭，方便吗？",
        "",
    ],
)
def test_a_bad_retelling_gives_way_to_a_plain_one(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, say: str) -> None:  # fmt: skip
    a, b = two
    _relayed(monkeypatch, say, {**NEED, "keep": ["又怕饭桌上接着吵"]})
    a.say(f"帮我问问{b.name}，{MUM[1]}")
    a.ok(f"/sky/{a.sky()['hand'][0]['m']}:go")
    move = b.sky()["moves"][0]
    assert (
        "told" not in move and move["line"] == f"{a.name}想元旦回家吃饭，你看可以吗？"
    ), move


def test_what_not_to_bring_up_crosses_only_when_said(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    need = {**NEED, "need": "一起吃火锅", "avoid": ["考试", "吵架"]}
    seen = _relayed(monkeypatch, "{who}想找你一起吃火锅，行吗？", need)
    a.say(f"帮我问问{b.name}，一起吃火锅，不聊考试")
    hand = a.sky()["hand"][0]
    assert hand["avoid"] == ["考试"] and hand["open"] == "一起吃火锅", hand
    # changed what to do: that is what gets asked
    a.ok(f"/sky/{hand['m']}:go", {"open": "一起喝咖啡"})
    assert "一起喝咖啡" in seen[0]


def test_still_talking_about_the_same_one(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge=_heard(b, fact=False))
    a.say(f"又跟{b.name}吵了一架，其实挺想回去的")
    _model(monkeypatch, judge=_heard(b))
    got = a.say("周末想回去吃顿饭，又怕饭桌上接着吵")
    assert got["content_json"].get("offer") is True, got
    assert b.sky()["moves"] == [] and a.sky()["hand"] == []


def test_a_wish_about_them_is_offered_whatever_the_model_marks(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge={"do": "listen", "who": "", "say": "会不会吵还不一定。"})
    first = a.say(f"今天又跟{b.name}吵了一架，气死了")
    assert not first["content_json"].get("offer"), first
    got = a.say("周末想回去吃顿饭，又怕饭桌上接着吵")
    assert got["content_json"].get("offer") is True, got
    # said more plainly: the one button is under the latest
    last = a.say("就想回家一起吃个饭")
    assert last["content_json"].get("offer") is True, last
    old = a.post(f"/sky/{got['id']}:plan")
    assert old.status_code == 409 and b.sky()["moves"] == []


@pytest.mark.parametrize(
    ("open_", "fine"),
    [
        ("帮我改改简历吧，就是担心你烦。", False),
        ("帮我改改简历吧，咱不聊秋裤。", False),
        ("帮我改改简历吧，先别说我。", False),
        ("帮我改改简历吧，红烧肉我吃了。", False),
        ("能帮我改改简历吗？", True),
    ],
)
def test_what_is_on_my_mind_stays_in_other_words_too(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch, open_: str, fine: bool) -> None:  # fmt: skip
    a, b = two
    _model(monkeypatch, judge=_heard(b), plan={**PLAN, "act": "帮我改简历", "mins": None, "open": open_, "keep": []})  # fmt: skip
    a.say(f"又跟{b.name}吵了一架，就因为秋裤")
    a.say("想让他陪我改改简历，又怕他烦")
    assert any(h["open"] == open_ for h in a.sky()["hand"]) is fine


def test_another_day_is_the_same_thing(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(
        monkeypatch,
        plan={
            **PLAN,
            "act": "一起喝咖啡",
            "open": "明天下午我有事，改到后天下午一起喝咖啡吧。",
        },
    )
    a.say(f"想约{b.name}明天下午喝咖啡")
    a.say("改成后天下午吧")
    hand = a.sky()["hand"][0]
    assert hand["open"].endswith("下午一起喝咖啡") and "有事" not in hand["open"], hand
    assert not hand["open"].startswith("明天")


def test_the_day_is_kept_whatever_the_thing(two: tuple[Sky, Sky]) -> None:
    a, b = two
    a.say(f"元旦想和{b.name}一起爬山，帮我问问TA")
    assert a.sky()["hand"][0]["open"] == "元旦一起爬山"


def test_another_day_does_not_sign_it(two: tuple[Sky, Sky], monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    a, b = two
    _model(
        monkeypatch,
        plan={**PLAN, "act": "一起看展", "open": "有人想约你一起看展。", "hide": True},
    )
    a.say(f"帮我约{b.name}明天下午看展，先别说是我")
    a.say("改成后天下午吧")
    assert a.sky()["hand"][0]["hide"]


def test_said_again_until_it_is_their_way(two: tuple[Sky, Sky], db: Session, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    from app.bump import listen as L

    a, b = two
    _memories(b, db, "别跟我说对不起，问我做什么菜就行")
    tries: list[str] = []

    def model(system: str, _user: str, *_: Any, shape: Any = None, **__: Any) -> Any:
        if "交来一个需求" not in system:
            raise TimeoutError
        for end in (
            "可以吗？",
            "那天做什么菜？",
        ):  # as listen.model does: once more when it is not good
            tries.append(end)
            try:
                return shape(
                    {
                        "say": f"{a.name}元旦想回家吃饭，{end}",
                        "used": "问我做什么菜就行",
                    }
                )
            except ValueError:
                continue
        raise TimeoutError

    monkeypatch.setattr(L, "model", model)
    a.say(f"帮我问问{b.name}，元旦想回去吃顿饭")
    a.ok(f"/sky/{a.sky()['hand'][0]['m']}:go")
    assert len(tries) == 2 and b.sky()["moves"][0]["told"].endswith("那天做什么菜？")


@pytest.mark.parametrize(
    "first, back, then, has",
    [
        ("想约个人吃饭", "想约谁？哪天？", "{b}，{day}中午", "吃饭"),
        ("想请人帮个忙", "找谁？帮什么忙？", "跟{b}借相机", "相机"),
    ],
)
def test_what_first_then_who(two: tuple[Sky, Sky], first: str, back: str, then: str, has: str) -> None:  # fmt: skip
    a, b = two
    assert a.say(first)["content"] == back
    a.say(then.format(b=b.name, day=DAY))
    hand = a.sky()["hand"]
    assert len(hand) == 1 and has in str(hand[0]["take"])


def test_looking_for_a_stranger_is_still_a_search() -> None:
    from app.bump.sky import _start

    assert _start("想约个人吃饭。") and _start("想请人帮个忙")
    for text in (
        "想找个人一起备赛",
        "想约林一吃饭",
        "找个会剪视频的人",
        "想约个人工智能方向的同学聊聊天吧",
    ):
        assert _start(text) is None, text


def test_noon_stays_noon_and_still_takes_the_time(two: tuple[Sky, Sky], db: Session) -> None:  # fmt: skip
    a, b = two
    asked(a, f"想约{b.name}{DAY}中午吃饭")
    move = b.sky()["moves"][0]
    assert "中午，" in move["plan"] and "点" not in move["plan"]
    b.ok(f"/bumps/{move['id']}:accept", {"plan": move["plan"]})
    day = move_day = None
    for who in (a, b):
        item = next(i for i in calendar.listing(db, who.id, now_cn().date()) if not i["own"])
        assert item["s"] is None and item["part"] == "中午"
        day = item["date"]
        assert move_day in (None, day)
        move_day = day
    today = now_cn().date()
    at = lambda s, e: calendar.clash(db, a.id, [{"date": day, "s": s, "e": e}], today)  # noqa: E731
    assert "中午有「" in at(12 * 60, 13 * 60) and at(15 * 60, 16 * 60) == ""
