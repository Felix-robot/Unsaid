"""Talking something over with one's own Tiro, before (or instead of) asking anyone.

Tiro listens and asks one thing at a time. When it is clear what happened, what is a guess and what this person
wants, it lays the three out and leaves the choice: let it rest, or ask the other person. Nothing here is sent to
anyone, and no memory is proposed from it."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.bump import listen as L
from app.bump import rules as U

logger = logging.getLogger(__name__)
TYPE = "bump_inner"
REST = re.compile(r"^(那?就?先放着|先放一放|算了，?先放着)")
RESTED = "好，就放这儿。想说的时候再来。"
MIND = re.compile(
    r"挺喜欢|喜欢上|喜欢(他|她|TA)|暗恋|在乎|算什么|没回我|不理我|怕(打扰|尴尬|被|烦|他|她|TA)|不敢(说|问|开口|约|见)"
    r"|(想|该|怎么)拒绝|难过|委屈|(好|很|太)(累|烦)|烦我|睡不着|孤独|吵架|冷战|分手|想(他|她)|想了很久|想说说|说说话|心里"
)
# asks for something to be done: that is for the asking side, or the normal agent
GO = re.compile(
    r"(想|要|帮我|替我|去)(再)?(约|喊|叫|问|拉|跟|让|请|找|借|陪)|帮我|和好|说开|写一段|查|搜|(^|[，,。])(约|叫|喊|拉)"
)
NOT_ASK = re.compile(r"拒绝|不想|不去|不见|离(他|她|TA)远|放下|安静(?!点)|休息|睡")
ADVICE = re.compile(r"怎么办|怎么说|怎么拒绝|该不该|要不要|建议|你觉得")
PUSHY = re.compile(r"建议你|你可以(试着|直接|先)|直接(去)?(问|说|告诉)|不如(直接|去)|想怎么开口|有我|已经有(个)?答案|有点数|挑个|找个(时间|机会|场合)")  # fmt: skip

LAID = "你说的我放在一起了，你看看。"
# 「其实就是想一起吃顿饭」「我想要一个说法」「就是不想去了」; not 「想说说」「想了很久」「我想是吧」
WISH = re.compile(
    r"(我|就|只|其实|还是|就是|只是)[^，。！？,!?]{0,4}(不想|想要|想|希望)(?!说说|了|是|不通|不明白|到|起)[^，。！？,!?]{2,20}|^想(?!说说|了|是|不|到|起)[^，。！？,!?]{2,20}"
)

PROMPT = """你是 Tiro，{me}的老朋友。TA在跟你说心里话。你现在只做一件事：听，帮TA听清自己。

【怎么说】
像朋友发微信，8 到 30 个字，接着往下说，别把TA的话加引号再念一遍。不用每句都问，难过、累的时候接一句就够。要问就只问一个TA好答的：是谁、想跟TA说什么、最怕哪样、最好是什么样。不追问哪一刻、从哪天开始、为什么这么想，不问「是真的还是借口」。TA答过的别再问。
「那句话」是TA想说、还没说出口的话。
不给办法，不劝TA去问、去说、去放下；TA明确问你怎么办，才给一句。不替对方解释，不猜对方怎么想，不给关系下定义，不夸，不讲道理，不说「我理解你」「这很正常」「有我在」「你心里已经有答案了」。
TA只是想说说、累了，就听着，不必追问，也不必整理。
对方是男是女没说过，就写 TA。

{plain}

【什么时候整理】
TA说清楚了自己想要什么（想见一面、想要个答案、想拒绝、想先歇歇），done 就是 true；说了三四句还没说清，也可以把已有的整理出来。{hurry}
done 为 true 时，say 只写一句短的，比如「我把你说的放在一起，你看看」，不再提问。
saw 是确实发生了的，guess 是TA猜的，want 是TA自己想要的。都用TA的原话，每条 20 字以内，没有就空着，不许补TA没说过的。

【不归你管】TA换了话题，问知识、要办事、写东西，other 写 true，别的随便。

只输出 JSON：{{"say":"","done":false,"other":false,"saw":[],"guess":[],"want":""}}"""


def _items(d: dict[str, Any], key: str, said: str) -> list[str]:
    raw = d.get(key) or []
    return [
        str(x).strip("。 ")[:30]
        for x in (raw if isinstance(raw, list) else [raw])
        if isinstance(x, str) and x.strip() and L.based(x, said)
    ][:3]


def talk(text: str, turns: list[dict[str, str]], me: str, rounds: int) -> dict[str, Any] | None:  # fmt: skip
    """{"say", "card"}; None when this is not about what is on their mind."""

    if U.harm(text):
        return {"say": U.HELP, "card": None}
    if U.threat(text):
        return {"say": U.CALL, "card": None}
    said = "\n".join([t["t"] for t in turns if t["r"] == "me"] + [text])
    wish = WISH.search(text) if rounds else None  # said it: no more questions
    hurry = "TA刚说出了想要什么，这次 done 一定是 true。" if wish else "已经说了好几句了，能整理就整理。" if rounds >= 3 else ""  # fmt: skip
    if ADVICE.search(text) and not wish:
        hurry = "TA在问你的主意：给一句具体的、做得到的，不反问。"
    try:
        d = L.model(
            PROMPT.format(me=me, hurry=hurry, plain=L.PLAIN),
            "\n".join(("TA：" if t["r"] == "me" else "你：") + t["t"] for t in turns)
            + "\n【TA现在说】"
            + text,
            heat=0.6,
            size=400,
            shape=L.fits(L.Inner),
        )
    except Exception:
        logger.warning("inner talk fell back", exc_info=True)
        return {"say": "嗯，我听着。最放不下的是哪件事？", "card": None}
    if d.get("other") is True:
        return None
    say = str(d.get("say") or "").strip()[:120] or "嗯，我听着。"
    if not re.search("[她他]", said):
        say = re.sub(r"(?<![吉其排])[她他](?!们|人)", "TA", say)
    if PUSHY.search(say) and not ADVICE.search(text):
        say = "嗯，我听着。你自己最想要的是哪样？"
    saw, guess = _items(d, "saw", said), _items(d, "guess", said)
    want = (_items(d, "want", said) or [""])[0]
    if wish:
        want = want or wish.group(0).strip("，, ")[:30]
    if not (wish or d.get("done") is True) or not want and not (saw and guess):
        return {"say": say, "card": None}
    # what happened is not a wish, a fear or a guess
    saw = [x for x in saw if not re.search(r"想|怕|猜|觉得|好像|难过|委屈|好累|不知道|拒绝", x) and x not in want]
    guess = [re.sub(r"^我?(猜|觉得)是?", "", x) for x in guess if x not in want]
    return {"say": LAID, "card": {"saw": saw, "guess": guess, "want": want}}


def to_ask(want: str) -> str:
    """What to take along if they decide to ask; empty when there is nothing to ask."""

    if NOT_ASK.search(want):
        return ""
    return want if re.search(r"约|见|一起|吃|喝|看|玩|聊|小声|安静点|还我|还钱|借|帮", want) else "找个时间聊聊"
