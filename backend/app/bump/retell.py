"""The other side's own Tiro: the same matter, said so that this person can take it in.

- What crosses is the need its owner approved, the time and what not to bring up. Never the talk behind it.
- It reads what its owner confirmed about themselves. None of that, nor the words it chose, ever goes back to the
  one who asked: they are kept in the recipient's own chat.
- The recipient is never shown the asker's own words. When no retelling is good, the program puts the matter in one
  plain sentence (service.asked).
"""

import json
import logging
import re
import uuid
from typing import Any

from pydantic import BaseModel
from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, AgentSession
from app.bump import calendar, rules
from app.bump import listen as L
from app.bump import service as S
from app.bump.models import AgentBump
from app.bump.sky import _HEART
from app.compliance import moderation

logger = logging.getLogger(__name__)

# wording: the copy window. In: {name}, {me}, {likes}, {plain}; the message is JSON with rel, need, when, avoid
TELL_PROMPT = """你是{name}自己的 Tiro。{me}的 Tiro 交来一个需求，你用{name}听得进去的方式告诉{name}。只输出 JSON。

{name}以前告诉过你的（只有你知道）：{likes}

- say：你对{name}说的话，15 到 50 个字，称{name}为「你」。说清是{me}想要什么、什么时候，最后让{name}能答可以或不行。
- 按{name}的偏好换说法：喜欢直接的就一句说完；不爱被催的就不催；爱听具体安排的就把时间放前面。偏好只用来决定怎么说、先说什么。{name}自己的安排（几点买菜、哪天上班）不念出来，也不据此加要求（「顺便多做一份」）；{me}没说几点、而{name}那天只有某个时段有空时，可以直接问那个时段方不方便（「你六点以后方便吗？」）。怕{me}出事的，第一句先说「没什么事」。不说「我知道你喜欢」「你说过」。也不解释自己为什么这样说（「这不算说教」）。{name}说过希望别人问TA什么，又和这件事有关，最后就问那一句，不能漏。
- 谁做什么，照需求里写的来：「{me}回家吃饭」是{me}回来，不是{name}回去。
- 消息里写着 only_tell 的，只是带句话：把 need 说清楚就完，不问可不可以、行不行，不加「你看」。
- 只转述需求里有的。不加事实、理由、地点、菜名，没给时间就不说时间，不替{me}道歉、说想念、说好话、许诺，不猜{me}的心情（不写「一直记着」「惦记」），不劝{name}答应。你是{name}的助手，不是{me}：不喊「妈」「爸」「老师」，提到{me}就叫名字。
- avoid 里的事一个字都不提，也不说「有件事TA不想提」。
- used：用到了哪一条偏好，照抄；没用到留空。

{plain}

{{"say":"","used":""}}"""

# feelings and pleas nobody may add on the asker's behalf
_ADDED = re.compile(
    r"惦记|记着|想念|想你|想您|舍不得|过意不去|对不起|抱歉|道歉|愧疚|后悔|心疼|担心|爱你|难得|特意|专门|一定要|千万|别让|答应(他|她|TA)吧"
)
_CALLS = re.compile(r"^(老?(妈|爸|哥|姐|弟|妹|爷爷|奶奶|外公|外婆|姥姥|姥爷|叔|姨)){1,2}[，,！!：:]")  # fmt: skip


# how they like to be spoken to, when it can be checked: what they want to be asked, and what must come first
_ASK_ME = re.compile(r"(?:问我|被问)(?:要|想)?([^，。；！？,\s]{2,10})")
_STARTLED = re.compile(r"怕.{0,12}(突然|出(了)?(什么)?事)")


class Said(BaseModel):
    say: L.Line = ""
    used: L.Line = ""


def _their_way(say: str, used: str, likes: list[str]) -> bool:
    """Said the way they once asked to be spoken to."""

    for like in likes:
        if m := _ASK_ME.search(like):
            pairs = {m.group(1)[k : k + 2] for k in range(len(m.group(1)) - 1)} - {"什么"}  # fmt: skip
            if not any(p in say for p in pairs):
                return False
        if _STARTLED.search(like) and not re.search(r"没(什么)?(大)?事|不是(什么)?急事|别担心", say):  # fmt: skip
            return False
    return bool(used) or not likes


def retell(
    session: Session, bump: AgentBump, rel: str, avoid: list[str], keep: list[str]
) -> None:
    """Called once, when the matter arrives, so it reads the same each time it is opened."""

    try:
        today = S.now_cn().date()
        likes = [m["text"] for m in S._memory_texts(session, bump.recipient_id)][:5]
        name = S._short(session, bump.sender_id, bump.recipient_id)
        who = S.SOMEONE if bump.ask else S._short(session, bump.recipient_id, bump.sender_id)  # fmt: skip
        need, bump_id, owner = bump.line, bump.id, bump.recipient_id
        when = "、".join(
            rules.win_words(w, today) for w in calendar.wins_of(bump.sender_items)
        )
        session.commit()  # no connection is held while the model writes
        days = set(rules.find_days(need + when, today))
        inside = {m for k in keep for m in _HEART.findall(k)}

        def shape(d: dict[str, Any]) -> str:
            got = Said.model_validate(d)
            say = got.say
            if not 8 <= len(say) <= 120 or who not in say:
                raise ValueError("not a message about them")
            if re.search(r"我(?!们)", say.replace("自我", "")) or _CALLS.match(say):
                raise ValueError("speaks as somebody else")
            if re.search(r"[他她]", say) and not re.search(r"[他她]", need):
                raise ValueError("guesses who they are")
            if any(m.group(0) not in need for m in _ADDED.finditer(say)):
                raise ValueError("adds what was never said")
            if any(w in say for w in [*avoid, *keep, *inside]):
                raise ValueError("brings up what was to stay")
            if only and re.search(r"[?？]|可以吗|行吗|行不行|好吗", say):
                raise ValueError("asks when there is nothing to ask")
            if re.search(r"你不是.{0,12}吗|(知道|记得)你|你说过", say):
                raise ValueError("recites what it knows")
            if set(rules.find_days(say, today)) - days:
                raise ValueError("another day")
            if days and not rules.find_days(say, today):
                raise ValueError("the day is missing")
            if not _their_way(say, got.used, likes):
                good.append(say)  # sound, only not in their way: written once more
                raise ValueError("not the way they like it")
            return say

        good: list[str] = []
        only = S.told_only(bump)
        card = {"rel": rel, "need": need, "when": when, "avoid": avoid, **({"only_tell": True} if only else {})}  # fmt: skip

        def write(**note: str) -> str:
            return str(
                L.model(
                    TELL_PROMPT.format(
                        name=name, me=who, likes="；".join(likes) or "（没有）", plain=L.PLAIN,
                    ),
                    json.dumps({**card, **note}, ensure_ascii=False),
                    timeout=8, heat=0.4, size=200, shape=shape,
                )
            )  # fmt: skip

        try:
            say = write()
        except Exception:
            if not good:
                raise
            try:  # told which one it left out
                missed = [
                    x for x in likes if not _their_way(good[-1], "-", [x])
                ] or likes
                say = write(
                    重写=f"上一稿「{good[-1]}」没照{name}希望的方式说，这条要用上：{missed[0]}"
                )
            except Exception:
                say = good[-1]
        L.bill(session, owner)
        moderation.check_texts(None, [say], kind="dm", user_id=owner)
        if message := _note(session, owner, bump_id):
            session.refresh(message, with_for_update=True)
            S._patch(session, message, told=say)
        session.commit()
    except Exception:
        session.rollback()
        logger.warning("not retold: the plain sentence is shown", exc_info=True)


def _note(
    session: Session, owner: uuid.UUID, bump_id: uuid.UUID
) -> AgentMessage | None:
    """The message that brought this matter, in the recipient's own chat."""

    rows = session.exec(
        select(AgentMessage)
        .join(AgentSession, col(AgentSession.id) == col(AgentMessage.session_id))
        .where(AgentSession.owner_id == owner, AgentMessage.role == "assistant")
        .order_by(col(AgentMessage.created_at).desc())
        .limit(30)
    ).all()
    return next(
        (m for m in rows if (m.content_json or {}).get("bump_id") == str(bump_id)), None
    )
