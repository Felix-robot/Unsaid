"""名片：每件事只写一次，写短，只写本人说过的。"""

from app.agent.short_card import short_card

SAID = "我学机械的，会画图和三维打印，想找人写个界面"


def _all(card: dict) -> str:
    boards = card.get("cards") or {}
    lines = [v for b in boards.values() for v in b.values() if isinstance(v, str)]
    return "".join([card.get("headline", ""), card.get("bio", ""), *lines])


def test_the_long_one_from_the_booth() -> None:
    card = short_card(
        {
            "headline": "学机械，会画图和三维打印",
            "bio": "机械专业，擅长画图和三维打印，手上在推进一个需要软件界面的项目，想找会写界面的同学一起做。",
            "cards": {
                "doing": {"summary": "学机械，会画图和三维打印，手上在推进一个需要软件界面的项目", "status": "已有项目"},
                "help_wanted": {"note": "想找人写个界面，最好懂前端开发", "options": ["招募成员", "求建议"]},
                "can_offer": {"summary": "画图和三维打印，有结构设计上的问题也可以找我聊"},
            },
            "tags": ["机械", "画图", "三维打印", "界面", "找前端", "协作", "硬件"],
        },
        SAID,
    )  # fmt: skip
    text = _all(card)
    assert len(text) <= 2 * len(SAID)
    for made_up in ("推进", "可以找我聊", "懂前端"):
        assert made_up not in text
    assert text.count("三维打印") == 1
    assert "界面" in card["cards"]["help_wanted"]["note"]
    assert "options" not in card["cards"]["help_wanted"]
    assert "doing" not in card["cards"] and len(card["tags"]) == 5


def test_what_they_dictated_stays_whole() -> None:
    bio = "写过两个小程序，也带过一支八个人的队伍，现在在学校的机器人实验室里负责视觉这一块，周末一般都在爬山"
    said = f"把我的简介改成：{bio}"
    assert short_card({"bio": bio}, said)["bio"].replace("，", "") == bio.replace("，", "")


def test_said_choices_stay() -> None:
    card = short_card(
        {"cards": {"help_wanted": {"note": "想招两个队友", "options": ["招募成员", "求资源"]}}},
        "想招两个队友",
    )
    assert card["cards"]["help_wanted"] == {"options": ["招募成员"], "note": "想招两个队友"}
