"""The Tiro page (主界面): Tiro answers, listens, or offers to go and ask.

- Every sentence gets an answer. What was on their mind is also kept as a "lamp" that nobody else can read.
- When it concerns someone they know, Tiro may put the talk together as one small request (a draft).
- Nothing leaves by itself: every draft, and every no, waits for its owner's tap.
- On the other side that person's own Tiro first looks at their calendar and brings one concrete proposal.
- One yes settles it, as long as the time was named by the one who asked; otherwise it goes back for a nod.

Everything that travels still goes through app.bump.service: only listed items, never the words themselves.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator
from sqlmodel import Session, col, select

from app.agent.memory import propose_memory
from app.agent.memory_voice import CREDENTIAL, GUESS, text_of
from app.agent.models import (
    AgentMessage,
    AgentPreference,
    AgentSession,
    MemoryItem,
    MemoryProposal,
    utc_now,
)
from app.agent.set_aside import in_use
from app.agent.style import WIT
from app.bump import calendar, inner, match, rules
from app.bump import listen as L
from app.bump import service as S
from app.bump.models import AgentBump
from app.content.service import avatars_for, hidden_author_ids, names_for

logger = logging.getLogger(__name__)
LAMP = "lamp"
MAX_LAMPS, MAX_PEOPLE, MAX_MOVES = 60, 12, 8
LAMP_DAYS = timedelta(days=30)

# said in the same breath as the wish: not yet a decision
HESITATES = re.compile(
    r"要不要|该不该|好不好意思|不敢|有点怕|又怕|怕(打扰|尴尬|被|烦|他|她|TA)|犹豫|纠结|不知道(该|要|怎么)|还没想好"
    r"|先别|先不|再想想|但是又|又不好意思|不好意思(说|开口|问|约)|如果我|万一"
)
DROP_IT = re.compile(r"^(那)?(还是)?(算了|不问了|不用了|先不)")
# what they say outright about how to go on comes first
JUST_LISTEN = re.compile(r"别分析|听我说|(别|不用|不要)给(我)?(建议|出主意)|先别说话")
QUIET = re.compile(
    r"别(去)?问(?!了?[，, ]?直接)|先(别|不)(去)?(说|问)|(别|不要)(告诉|跟).{0,6}说|只是(说说|吐槽|随便)|随便说说|就是说说"
)
JUST_DO = re.compile(
    r"(别|不用)(再)?问我?了?[，, ]*(直接|就)|直接(去|帮我)(做|问|说|约)"
)


# an order to Tiro: go and ask
ORDER = re.compile(r"(帮我|替我|你)(再)?(去)?(问|约|叫|喊|跟|找|请|催)|去(问|约)")
# the same as a wish: an order only without a doubt in it
# 「帮我找个会剪视频的」「想找人聊聊」: somebody, not the one spoken of last
ANYONE = re.compile(
    r"(找|约|叫|喊|请|招|拉|缺|跟|和|有没有)(一)?(个|位|名|几个|几位|点)?(人(?!家)|会|能|懂|做|搞|队友|搭子|同学|朋友(?!圈))|找(一)?(个|位|几个)"
)
TO_DO_WITH = re.compile(
    r"(想|要是能|好想)[^，。！？,!?]{0,10}(回去|回家|见|约|一起|吃|喝|看展|看电影|听我|陪|借)"
)
LATER = re.compile(r"先别|先不|再想想|再说吧|还没想好|算了")
WISH = re.compile(r"^我?(想|要)?(约|请|找)|^我?(想|要)(让|叫|喊)")
# small enough to ask of anyone one knows: who they are to each other changes nothing
SMALL = re.compile(
    r"聊|吃|喝|饭|咖啡|火锅|看展|电影|散步|逛|打球|爬山|唱歌|没还|还我|还给我|催"
)
NOT_ORDER = re.compile(r"怎么|为什么|如何|该不该|和好|说开|道歉")


def _unsure(text: str) -> bool:
    """「问问TA要不要来」 is the question to carry, not their own doubt."""

    return bool(HESITATES.search(HIDE.sub("", re.sub(r"问.{0,12}?要不要", "", text))))


# asked of Tiro
TO_TIRO = re.compile(
    r"你(觉得|会不会|能不能|是不是|知道|可以|怎么)|为什么|什么是|[?？]$"
)
THEM = re.compile(
    r"(?<!其)(?<!吉)他(?!人|们)|她(?!们)|(?<![A-Za-z])TA(?![A-Za-z]|们)", re.I
)
# a feeling without anyone in it
FEEL = re.compile(
    r"累|难受|难过|开心|高兴|委屈|想哭|压力|睡不[好着]|失眠|舍不得|孤单|害怕|喜欢(他|她|TA|上)|想(他|她|TA)(了|$)|后悔|焦虑|郁闷",
    re.I,
)


# ---------- listening ----------
def _kind(text: str) -> str:
    if inner.WISH.search(text) or re.search(
        r"^想|想(见|约|要|跟|和|再|问|让|请)", text
    ):
        return "want"
    if re.search(r"是不是|会不会|怕|担心|大概|可能|好像|肯定|万一|觉得", text):
        return "guess"
    if re.search(r"[没不]回|[了过]$|昨天|今天|上次|刚才|那天", text):
        return "saw"
    return "feel"


def _lamp(text: str) -> dict[str, str]:
    """Kept as it was said, in one piece."""

    text = " ".join(text.split())
    return {"t": text if len(text) <= 40 else text[:39] + "…", "k": _kind(text)}


# wording of these two: the copy window
JUDGE_PROMPT = """{me}在跟你说话，你是TA的 AI 助手 Tiro，也是老朋友。给你的是最近几句对话，最后一句是刚说的。对话里涉及的、{me}认识的人：{people}。先判断最后一句要你做什么，再按需要写一句话，只输出 JSON。

do 只能是四种：
- answer：要一个答案、建议、一段文字，或者随口聊天。提到了别人，但不用去问那个人就能答的，也是 answer（「小满生日送什么」「怎么跟室友开口」）。问你自己的事（「你会告诉别人吗」）也是 answer。
- listen：在说心事、犹豫、担心、难过，还没决定要不要做。提到想见谁、想约谁，但带着犹豫，也是 listen（「想约他，又怕他忙」）。「先别去」「算了」也是 listen。
- ask：明确要你去跟某个人说、去问、去约，或者直接说了要跟谁做什么、没有犹豫（「想约小满明天下午喝咖啡」）。
- need：已经明确要去找人，但看完整段对话，还是不知道找谁，或者不知道找TA做什么（「帮我找一下小满」）。

说的是过去的事、转述别人的话，不算 ask。拿不准要不要去找人，就不是 ask。

who：ask 和 need 时要找的人（listen 时见最后一段），只能照抄上面列出的名字；「他」「她」指对话里最近说到的那个人；不在上面的、不知道的，留空。

say：answer 和 ask 时留空。need 时只问缺的那一样，15 字以内。listen 时回{me}一句，8 到 35 个字：
- 先弄清TA和说到的那个人现在是什么关系（刚认识、朋友、喜欢但没说、在一起、分开了、家人、同事），从对话和「已知」里找。找不到，而这句话该怎么回要看关系的（想见、没回消息、怕打扰、喜欢、想TA、闹别扭），就只问关系，不说别的：「你们现在是什么关系？」「TA是你什么人呀？」。对话里已经说了室友、组长、妈妈这类身份的，算知道了；「已知」里写了这个人是谁的，也算知道了，绝不再问。想请人帮忙做件事的（听一遍、看一眼、借东西），不用问关系，哪怕怕麻烦人家。
- 知道关系以后，照这层关系来回：刚认识的不当成老朋友，分开了的不当成还在一起。
- 接着TA刚说的事往下说。要么问一个TA好答的（是哪件事、想跟TA说什么、最怕哪样），要么点出TA话里哪些是发生了的、哪些是TA猜的。
- TA说了「听我说」「别分析」「别给建议」：不给建议，不提问，不分析，只短短应一句，让TA接着说。
- TA只是累了、难过：不问，短短接一句。
- TA说的是开心的事、好玩的事、小抱怨：别一本正经地采访TA。{wit}
- TA想找人帮忙又不好开口：说清哪样是TA猜的，再说这件事能小到什么程度，大小按TA自己说的来，说完就停，不再问（别的事的例子：「她烦不烦还不知道。就看一页排版，几分钟的事」）。不叫TA自己去发消息、发录音，不替TA写开场白，不催。
- 不猜不在场的人怎么想，不把TA的话换个词再说一遍，TA答过的不再问。
- 对方是男是女没说过，就写 TA。

「已知」（{me}以前告诉过你的，只用来回{me}，别照念）：{known}

{plain}

另外四件事，只在 listen 而且说到了上面列出的某个人时才判断，那个人写进 who；别的情况全是 false，拿不准也是 false：
- lasts：这件事过几天还在，不是一时的气话或情绪。
- theirs：下一步要靠那个人回一句话才能定：去不去、还不还、行不行、做到哪了。
- changes：那个人怎么回答，会改变{me}接下来怎么做。
- fact：{me}说了一件具体的事或一个明确的愿望。只有猜测、只有情绪是 false。
例子：「老周借我的书一个月没还，我下周考试要用」四样都是 true。「想去看海，老周说过他也想去」四样都是 true。「今天被老周气死了」四样都是 false。「老周是不是讨厌我」fact 是 false。

{{"do":"listen","who":"","say":"","lasts":false,"theirs":false,"changes":false,"fact":false}}"""

SPLIT_PROMPT = """你是 Tiro，{me}的老朋友。TA在跟你说心里的事。给你的是最近几句对话，最后一句是刚说的。回TA一句，8 到 35 个字，只输出 JSON。

- 先弄清TA和说到的那个人现在是什么关系（刚认识、朋友、喜欢但没说、在一起、分开了、家人、同事），从对话和「已知」里找。找不到，而这句话该怎么回要看关系的（想见、没回消息、怕打扰、喜欢、想TA、闹别扭），就只问关系，不说别的：「你们现在是什么关系？」「TA是你什么人呀？」。对话里已经说了室友、组长、妈妈这类身份的，算知道了；「已知」里写了这个人是谁的，也算知道了，绝不再问。想请人帮忙做件事的（听一遍、看一眼、借东西），不用问关系，哪怕怕麻烦人家。
- 知道关系以后，照这层关系来回：刚认识的不当成老朋友，分开了的不当成还在一起。
- 接着TA刚说的事往下说。要么问一个TA好答的（是哪件事、想跟TA说什么、最怕哪样），要么点出TA话里哪些是发生了的、哪些是TA猜的。
- TA说了「听我说」「别分析」「别给建议」：不给建议，不提问，不分析，只短短应一句，让TA接着说。
- TA只是累了、难过：不问，短短接一句。
- TA说的是开心的事、好玩的事、小抱怨：别一本正经地采访TA。{wit}
- TA想找人帮忙又不好开口：说清哪样是TA猜的，再说这件事能小到什么程度，大小按TA自己说的来，说完就停，不再问（别的事的例子：「她烦不烦还不知道。就看一页排版，几分钟的事」）。不叫TA自己去发消息、发录音，不替TA写开场白，不催。
- 不猜不在场的人怎么想，不把TA的话换个词再说一遍，TA答过的不再问。
- 对方是男是女没说过，就写 TA。

「已知」（{me}以前告诉过你的，只用来回{me}，别照念）：{known}

{plain}

{{"say":""}}"""
HEARD = "听到了，先放在你这儿。"
GO_ON = "好，你说，我听着。"
LOOK = "写好了，你看一眼，行就点「去问」。"
AGAIN = "没整理好，再说一遍想让我问什么。"
HERE = "嗯，你接着说，我听着。"


class Judged(BaseModel):
    do: Literal["answer", "listen", "ask", "need"]
    who: str = ""
    say: Annotated[L.Line, BeforeValidator(lambda v: v or "")] = ""
    # after Muse's rule for what is worth keeping. All four, or Tiro does not offer to go and ask
    lasts: bool = False
    theirs: bool = False
    changes: bool = False
    fact: bool = False


def judge(
    text: str, me: str, names: list[str], turns: str, known: str
) -> Judged | None:
    """Answer, listen, go and ask, or ask what is missing. In doubt nobody is contacted."""

    def shape(d: dict[str, Any]) -> Judged:
        got = Judged.model_validate(d)
        if got.do == "listen" and not got.say:
            raise ValueError("no answer")
        if got.who not in names:
            got.who = ""
        return got

    try:
        return L.model(
            JUDGE_PROMPT.format(me=me, people="、".join(names) or "（没有）", known=known, plain=L.PLAIN, wit=WIT),
            f"{turns}我：{text}", timeout=10, heat=0.3, size=300, shape=shape,
        )  # fmt: skip
    except Exception:
        logger.warning("not judged: answered as usual", exc_info=True)
        return None


def listen(text: str, me: str, turns: str, known: str) -> str:
    try:
        return L.model(
            SPLIT_PROMPT.format(me=me, known=known, plain=L.PLAIN, wit=WIT), f"{turns}我：{text}",
            timeout=8, heat=0.7, size=160, shape=L.one_line("say", bool),
        )  # fmt: skip
    except Exception:
        logger.warning("nothing to say but the plain line", exc_info=True)
        return HEARD


NOTHING = "（没有）"


def _known(session: Session, user_id: uuid.UUID, who: list[dict[str, Any]]) -> str:
    """What they once confirmed about these people. Only for talking to its owner: never for a request (plan)."""

    names = [n for p in who for n in S._called(p["name"])]
    preference = session.get(AgentPreference, user_id)
    if not names or (preference is not None and not preference.use_memory):
        return NOTHING
    now = utc_now()
    out = []
    for row in session.exec(
        select(MemoryItem)
        .where(
            MemoryItem.owner_id == user_id,
            MemoryItem.confirmation_status == "CONFIRMED",
            col(MemoryItem.revoked_at).is_(None),
            in_use(),
        )
        .order_by(col(MemoryItem.created_at).desc())
    ).all():
        if row.valid_until and S._aware(row.valid_until) <= now:
            continue
        text = text_of(row.content)
        if any(n in text for n in names):
            out.append(text[:80])
    out += [f"{p['name']}就是我的{p['name']}" for p in who if KIN.search(p["name"])]
    return "；".join(out[-3:]) or NOTHING


ASKED_WHO = re.compile(r"什么关系|(你|你们)的?什么人|怎么认识")
UNSAID = re.compile(r"不知道|不想说|不告诉|别记|别问|说不清|[?？]")


def _keep_relation(
    session: Session, user_id: uuid.UUID, chat_id: uuid.UUID, name: str, text: str
) -> None:
    """They said who this is to them. It waits on the memory page until they confirm it."""

    text = " ".join(text.split()).strip("。！!，, ")
    if len(text) > 30 or any(r.search(text) for r in (UNSAID, CREDENTIAL, GUESS)):
        return
    content = {"text": f"我和{name}的关系：{text}"}
    had = select(MemoryProposal).where(MemoryProposal.owner_id == user_id)
    if any(p.content == content for p in session.exec(had).all()):
        return
    propose_memory(
        session, owner_id=user_id, memory_type="RELATIONSHIP", content=content,
        source_type="CONVERSATION", source_id=None, confidence=0.9, session_id=chat_id,
    )  # fmt: skip


def _think(
    session: Session, user_id: uuid.UUID, text: str, people: list[dict[str, Any]],
    talk: list[AgentMessage], say: str = "", offer: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """Tiro says something back. offer: whom it could go and ask. That is a question under the answer, nothing more:
    the request is only written once they tap it (draft_offer)."""

    if not say:
        me = names_for(session, user_id, [user_id])[user_id][0]
        whom = people or _last_named(session, user_id, talk)
        say = listen(text, me, _script(talk), _known(session, user_id, whom))
        if _RELATION.search(say) and whom and all(_plain_who(p["name"], text) for p in whom):  # fmt: skip
            say = HEARD
        L.bill(session, user_id)
    who = offer or (people[0] if len(people) == 1 else None)
    return say, {
        "type": LAMP, "lamps": [_lamp(text)],
        "who": who["id"] if who else None, "name": who["name"] if who else None,
        **({"offer": True} if offer and _may_offer(session, user_id, offer["id"], text, talk) else {}),
    }  # fmt: skip


def _quiet(
    session: Session, user_id: uuid.UUID, text: str, people: list[dict[str, Any]],
    talk: list[AgentMessage], say: str = "",
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """They said to only listen: no advice, no question, no offer. The sentence that said so is always in what the
    model reads, however long ago it was."""

    if not say and not any(m.role == "user" and JUST_LISTEN.search(m.content) for m in talk):  # fmt: skip
        rows = session.exec(
            select(AgentMessage)
            .where(
                AgentMessage.session_id == talk[0].session_id,
                AgentMessage.role == "user",
                AgentMessage.seq < talk[0].seq,
            )
            .order_by(col(AgentMessage.seq).desc())
            .limit(200)
        ).all()
        said = next((m for m in rows if JUST_LISTEN.search(m.content)), None)
        talk = [said, *talk] if said else talk
    say, card = _think(session, user_id, text, people, talk, say=say)
    if re.search(r"[?？]|(吗|(?<!着)呢)。?$|还是", say):
        say = HERE  # asked something after all
    return say, {**card, "quiet": True}


def _may_offer(
    session: Session, user_id: uuid.UUID, who: str, text: str, talk: list[AgentMessage]
) -> bool:
    if QUIET.search(text) or S.open_between(session, user_id, uuid.UUID(who)):
        return False
    if not talk:
        return True
    earlier: list[AgentMessage] = []
    for m in session.exec(
        select(AgentMessage).where(
            AgentMessage.session_id == talk[0].session_id,
            col(AgentMessage.created_at) > utc_now() - TALK_FOR,
        )
    ).all():
        cj = m.content_json or {}
        if m.role == "user" and (QUIET.search(m.content) or JUST_LISTEN.search(m.content)):  # fmt: skip
            return False
        # once in a talk, whatever became of it
        if cj.get("who") == who and ("offer" in cj or cj.get("type") == S.DRAFT):
            if cj.get("offer") is not True or not TO_DO_WITH.search(text):
                return False
            earlier.append(m)
    for (
        m
    ) in earlier:  # nobody tapped it, and now they say it more plainly: it moves here
        S._patch(session, m, offer="moved")
    return True


def draft_offer(
    session: Session, *, user_id: uuid.UUID, message_id: uuid.UUID
) -> AgentMessage:
    """「要不要我去问问 TA？」 was tapped: now the talk is put together. It still waits for its owner."""

    message, cj = _draft(session, user_id, message_id)
    if not cj.get("offer") or cj["offer"] is not True:
        raise S.BumpError("BUMP_DRAFT_DONE", "这件事已经处理过了", 409)
    who = uuid.UUID(cj["who"])
    if not S.can_ask(session, user_id, who):
        raise S.BumpError("BUMP_PEER_UNAVAILABLE", "现在联系不上 TA", 404)
    if S.open_between(session, user_id, who):
        raise S.BumpError("BUMP_OPEN", "上一件事还没说完，先等 TA 回话", 409)
    before = S._user_says(session, message.session_id, message.seq)
    k = next((k for k in range(len(before) - 1, -1, -1) if before[k].role == "user"), None)  # fmt: skip
    if k is None:
        raise S.BumpError("BUMP_DRAFT_NOT_FOUND", "没有找到这件事", 404)
    got = plan(session, user_id, before[k].content, S._one(session, user_id, who), before[:k])  # fmt: skip
    if got is None:
        raise S.BumpError("BUMP_NOT_READY", "没整理好，再点一次试试", 503)
    session.refresh(message, with_for_update=True)
    if (message.content_json or {}).get("offer") == "taken":
        raise S.BumpError("BUMP_DRAFT_DONE", "这件事已经处理过了", 409)
    S._patch(session, message, offer="taken")
    made = S._say(session, user_id, *got, message.session_id)
    session.commit()
    session.refresh(made)
    return made


# ---------- 「帮我问问他」: the talk so far, made into something easy to say yes or no to ----------
class Plan(BaseModel):
    lack: L.Line = ""
    act: L.Line = ""
    mins: int | None = None
    detail: L.Line = ""
    open: L.Line = ""
    give: L.Line = ""
    keep: L.Texts = []
    hide: bool = False


# wording: the copy window. In: {me}, {name}, {plain}, and the talk so far with this sentence last. Out: Plan
PLAN_PROMPT = """{me}想让你去跟{name}说一件事。给你的是{me}和你最近的对话，最后一句是刚说的。你要替{me}想好怎么开口，让{name}一眼看懂、好答应也好拒绝。只输出 JSON。

第一步，先看够不够了解。要把话说好，得知道：{name}是{me}什么人；具体要{name}做什么；请人帮忙的，还要知道{me}自己先做了什么、卡在哪。
- 对话里找不到、又会改变说法的，在 lack 里只问最要紧的那一样，15 字以内，别的字段留空。先问关系，再问做到哪一步了。
- 约朋友吃饭、催还东西这种小事，知道做什么就够了，不用问做到哪一步。对话里有「朋友」「室友」「学长」这类词，就是关系说过了，绝不再问。
- 关系和卡在哪都说过了，就是够了，不再问别的（问没问过对方、凑了多少、什么时候，都不问）。
- 你已经问过一次、{me}答了，就别再问，用现有的整理。

第二步，够了就写。
- act：要{name}做的一件事，站在{name}那边写，动词开头，16 字以内，不出现{name}的名字，不用「请」「问」「约」「帮我问」开头（「明天下午一起喝咖啡」「听我讲一遍三分钟路演」「把借我的书还我」「借我两百块」）。
  {me}只是要你带句话（「跟TA说一声……」「告诉TA……」「转告TA……」）：act 就是那句话的意思，写清是谁（「{me}想买本新的书还你」「{me}明天晚点到」），绝不改成「听我说几分钟」；mins 写 null，detail、give 留空；open 只把这句话说清楚，可以短，不加请求。
- mins：要{name}花多少分钟，整数，把说意见的时间也算上，尽量小。还东西、给准话这类不占时间的写 null。
- detail：给{name}看的，20 字以内：只要做到哪一点就够，挑{me}正卡着、别人才看得出来的。{me}说过什么时候要用，也写在这里。看不出来就留空。
- open：替{me}写给{name}的一段话，用{me}的口气说「我」，30 到 80 个字，按两个人的关系来：
  · 向比自己有经验的人请教（老师、学长、前辈）：谦虚，用「您」或「学长」这类合适的称呼。先说自己已经做了什么、卡在哪，再说只占TA多少时间、只请TA看哪一点。让TA看出你认真准备过，不会白花TA的时间。不卑微，不说「打扰了」「百忙之中」「不好意思」，不堆夸奖。
  · 朋友、室友：像平时说话，直接说事，不客套。
  · 关系淡了或尴尬的：短，留余地，不提旧账。
  · 对方正难过、刚受挫：只说要一起做的事，不提那件难过的事，不安慰，不让TA觉得被可怜。{me}说了「不聊什么」，就照着说一句「不聊什么」。
  谁借了谁的、谁帮谁，方向照原话，写完对一遍：{name}借了{me}的书，写「我借你的那本书」是错的，要写「你上次借走的那本书」。
  只写对话里有的事实，没说过的努力、身份、经历、有几个人、在哪见，一个字都不加（不写「就我们俩」）。
- give：请人帮忙时，{me}能回给{name}的一件小事，15 字以内，要做得到（「改完的版本发您看」）。这是你替{me}提的，{me}会先看到。只写跟这件事直接有关的，不替{me}许诺还钱日期、花钱、请客。借钱、借东西、约见面、催还的留空。open 里不写它。
- keep：{me}说过、不该带给{name}的话，照抄原话：担心、心情、自己的难处。open 和 detail 里也不能出现。没有就给空列表。
- hide：默认 false，写名字。只有两种情况写 true：{me}说了先别说是谁；或者名字本身会让{name}为难，而这件事不知道是谁也能答。写 true 时，detail 留空，act、open 里都不能露出是谁，也不提「先别说是我」，open 开头写「有个你认识的人」。

{plain}

{{"lack":"","act":"","mins":10,"detail":"","open":"","give":"","keep":[],"hide":false}}"""
# 「帮我跟妈妈说一声，我想买本新的还她」: a message to hand over, nothing is asked of them
TELL = re.compile(
    r"(跟|和|给|对|向).{1,8}(说一声|说一下|说声|带(句|个)话)|(告诉|转告|通知)(一下|一声)?"
)
NOT_TELL = re.compile(r"别(跟|和|告诉|说)|不(要|想|用|敢)(跟|和|告诉|说)|(问问|问一下|问一声|问下)|能不能|可不可以|愿不愿意|有没有空|告诉我|跟我说")  # fmt: skip
PASS_ON = re.compile(
    r"(帮|替)我(去)?问|(去|先)?问(问|一下|一声|下)|(去|帮我)问(他|她|TA)|帮我(去)?(说|约)"
)
# what is left of 「帮我问问他能不能帮忙」 once this is taken out: nothing new
_EMPTY = re.compile(
    r"那?你?(就|先)?|帮我|替我|去|问问|问一下|问一声|问下|问|说一声|说说|说|约|他|她|TA|吧|一下|能不能|可不可以|可以吗|行不行|愿不愿意|有没有空"
    r"|(下下|下|这|本)?(个)?(周|星期|礼拜)[一二三四五六日天末]|今天|明天|后天|今晚|明晚|早上|上午|中午|下午|傍晚|晚上|(大概|大约)?[一二两三四五六七八九十半\d]+(个)?(点|分钟|小时)半?(以后|之后|之前)?|有空|空"
    r"|方不方便|帮(个)?忙|帮|这(个|件)?事?|刚才(说)?的?|好吗|吗|呢|[，。！？,!?\s]",
    re.I,
)
TALK_FOR = timedelta(hours=6)


def _talk(before: list[AgentMessage]) -> list[AgentMessage]:
    """This talk's last turns; nothing from another day."""

    return [
        m
        for m in before[-12:]
        if (m.content.strip() or (m.content_json or {}).get("type") == S.DRAFT)
        and S._aware(m.created_at) > utc_now() - TALK_FOR
    ]


def _from_things(
    session: Session, user_id: uuid.UUID, person: dict[str, Any], talk: list[AgentMessage]
) -> list[AgentMessage]:  # fmt: skip
    """What was said about this person, just now, in the talks behind the things on the planet (app/bump/things.py).
    Someone else's matter never comes along."""

    here = {m.session_id for m in talk}
    rows = session.exec(
        select(AgentMessage)
        .join(AgentSession, col(AgentSession.id) == col(AgentMessage.session_id))
        .where(
            AgentSession.owner_id == user_id,
            AgentSession.status == "ACTIVE",
            col(AgentSession.title).like(f"{S.THING}%"),
            col(AgentMessage.created_at) > utc_now() - TALK_FOR,
        )
        .order_by(col(AgentMessage.created_at), col(AgentMessage.seq))
    ).all()
    out: list[AgentMessage] = []
    for i, m in enumerate(rows):
        # a copy is still in the main talk
        if m.role != "user" or m.session_id in here or (m.content_json or {}).get("from"):  # fmt: skip
            continue
        reply = next((r for r in rows[i + 1 :] if r.session_id == m.session_id), None)
        cj = (reply.content_json or {}) if reply and reply.role == "assistant" else {}
        named = [p["id"] for p in S.named_people(session, user_id, m.content)]
        if named == [person["id"]] or not named and cj.get("who") == person["id"]:
            out.append(m)
    return out[-6:]


def _script(talk: list[AgentMessage], heard: bool = True) -> str:
    """heard=False: without what Tiro said while listening, which may draw on what it knows."""

    return "".join(
        f"{'我' if m.role == 'user' else 'Tiro'}：{' '.join(m.content.split())[:200]}\n"
        for m in talk
        if m.content.strip() and (heard or (m.content_json or {}).get("type") != LAMP)
    )


# they asked for it themselves: then it must not go out signed
HIDE = re.compile(r"(别|不要|不用|先不)(告诉|跟|和)?(他|她|TA|对方)?(说|提|讲|写)?(出)?(是我|是谁|我是谁|名字|我的名字)|匿名|不署名", re.I)  # fmt: skip
_RELATION = re.compile(r"关系|什么人|怎么认识")
# saved under what they are: 「妈妈是你什么人？」 must never be asked
KIN = re.compile(
    r"^(我(的)?)?(老|小|大|二|三)?(妈妈?|爸爸?|母亲|父亲|姐姐?|哥哥?|弟弟?|妹妹?|爷爷|奶奶|外公|外婆|姥姥|姥爷|老婆|老公|媳妇|男朋友|女朋友|对象"
    r"|叔叔?|舅舅?|姑姑?|姑妈|姨妈?|阿姨|婶婶?|表[哥姐弟妹]|堂[哥姐弟妹]|儿子|女儿|宝宝|闺蜜|室友|舍友|同桌|同学|同事|朋友|师傅|师父|师兄|师姐|师弟|师妹|学长|学姐|学弟|学妹|导师|组长|班长|辅导员|老板|房东|邻居)$"
    r"|(老师|导师|学长|学姐|师兄|师姐|阿姨|叔叔|老板|经理|教练)$"
)


def _plain_who(name: str, said: str = "") -> bool:
    """Who this is to them is in the name itself, or was said right by it (「我室友周然」)."""

    n = re.escape(name)
    word = r"(妈妈?|爸爸?|姐姐?|哥哥?|弟弟?|妹妹?|室友|舍友|同学|同事|朋友|闺蜜|老师|导师|组长|学长|学姐|师兄|师姐)"
    return bool(
        KIN.search(name.strip())
        or re.search(rf"我(的)?{word}{n}|{n}是我(的)?.{{0,4}}{word}", said)
    )



_HEART = re.compile(
    r"怕|担心|吵|惦记|可怜|难受|难过|生气|气死|尴尬|委屈|后悔|讨厌|舍不得|旧账|喜欢你|烦"
)
_AVOID = re.compile(r"(别|不|不要|不许|先不)(再)?(提|聊|说(?!好|定|一声|不)|谈|问)")


class Need(BaseModel):
    lack: L.Line = ""
    rel: L.Line = ""
    need: L.Line = ""
    when: L.Line = ""
    avoid: L.Texts = []
    keep: L.Texts = []


# wording: the copy window. In: {me}, {name}, and the talk so far with this sentence last. Out: Need
NEED_PROMPT = """{me}想让你去找{name}。给你的是{me}和你最近的对话。你只替{me}交出最根本的需求，交给{name}的 Tiro，由它去跟{name}说。只输出 JSON。

- lack：看不出{name}是{me}什么人，或看不出到底想要什么，就在这里问一句，15 字以内，别的留空。对话里有「我妈」「室友」「朋友」这类词，就算知道关系。{me}没直说想要什么，但说过想做的事（回家吃饭、见一面），就用那件事，不算不清楚。
- rel：{name}是{me}什么人，一个词。
- need：最根本想要的一件事，15 字以内，开头写清谁来做：{me}自己做的写「{me}周末回家吃饭」，要{name}做的写「你十二点后戴耳机」，一起做的写「一起打球」。看{me}舍不得什么、想靠近什么，写成两个人能一起做的事。不是吵架的由头，不是情绪，也不是「让{name}别再怎样」；只有{me}要的就是对方改一个具体做法时才写那个做法（「十二点后戴耳机」）。不出现{name}的名字，不用「约」「让」开头。
- when：{me}说过的时间，照抄；没说就留空。
- avoid：{me}明说了别提、别聊的事，只写话题（「考试」「吵架」）。会露出{me}心情或秘密的（「别说我后悔了」「别说我想TA」）绝不写在这里，放进 keep。没有就给空列表。
- keep：{me}说过的担心、心情、气话、旧事，照抄原话，这些不交出去。

{{"lack":"","rel":"","need":"","when":"","avoid":[],"keep":[]}}"""

# doing something together, or going to see them: there is nothing to explain, the other side's Tiro finds the words
MEETING = re.compile(
    r"回去|回家|吃|喝|见(个|一)?(一)?面|看展|电影|散步|逛|打球|爬山|唱歌|聚"
)
FAVOUR = re.compile(
    r"借|还(给)?我|没还|听我|教|帮我|帮忙|接我|送我|改(?!成|到|天|期|约|时间|个时间|下时间|一下时间)|催"
)


def _need(
    me: str, person: dict[str, Any], matter: list[str], said: str, script: str,
) -> dict[str, Any] | None:  # fmt: skip
    """The one thing they want from this person, and nothing around it. It always comes to something:
    when the model fails, it is read from the sentence itself."""

    today = S.now_cn().date()
    names = "|".join(re.escape(n) for n in [me, *S._called(me), person["name"], *S._called(person["name"])])  # fmt: skip
    day = r"(下下|下|这|本)?个?(周|星期|礼拜)[一二三四五六日天末]|今天|今晚|明天|明晚|后天|元旦|早上|上午|中午|下午|傍晚|晚上"
    hour = r"([一二两三四五六七八九十]+|\d+)点(半)?(钟)?"

    def act(v: str) -> dict[str, Any]:
        v = re.sub(rf"{names}|{day}|{hour}|TA|[你您他她]|我(?!们|的|家)", "", v)
        v = re.sub(
            r"^(想|要|约|请|让|跟|和|能不能|要不要|一起|去(?=[吃喝看逛打爬唱]))+", "", v
        )
        return rules.clean({"kind": "act", "act": v}, today)

    def shape(d: dict[str, Any]) -> dict[str, Any]:
        n = Need.model_validate(d)
        item = act(n.need)
        bare = re.sub(r"[^\w]|一起", "", item["act"])
        if len(bare) > 14 or _HEART.search(bare):
            raise ValueError("more than the need")
        # 「回家吃饭」 for 「回去吃顿饭」 is the same thing
        if sum(c in said for c in bare) < 0.7 * len(bare):
            raise ValueError("a matter they never named")
        # only what they said not to bring up; what the model thinks is sore stays here
        avoid = [a[:12] for a in n.avoid if re.search(rf"(别|不要|不用|先不|不)(再)?(提|聊|说|谈|问)[^，。！？]{{0,4}}{re.escape(a)}", said)]  # fmt: skip
        keep = [
            k[:40] for k in n.keep if L.based(k, said) and not _theirs(item["act"], k)
        ]
        return {"act": item, "rel": n.rel[:8], "avoid": avoid[:3], "keep": keep[:5]}

    try:
        return dict(L.model(
            NEED_PROMPT.format(me=me, name=person["name"]), script, timeout=8, heat=0.2, size=300, shape=shape,
        ))  # fmt: skip
    except Exception:
        logger.warning("need read from the sentence itself", exc_info=True)
    clauses = [c for c in re.split(r"[，。！？,!?；;\s]+", "，".join(matter)) if c]
    keep = [
        c[:40]
        for c in clauses
        if _HEART.search(c) or re.search(r"想(她|他|TA)$|别说", c)
    ]
    for clause in clauses:
        if (m := MEETING.search(clause)) and not re.search(r"怕|担心|不想", clause):
            start = max((x.end() for x in re.finditer(rf"想|要|约|一起|{names}|{day}", clause[: m.start()])), default=0)  # fmt: skip
            try:
                return {
                    "act": act(clause[start:]),
                    "rel": "",
                    "avoid": [],
                    "keep": keep[:5],
                }
            except ValueError:
                continue
    return None


def _matter(text: str, talk: list[AgentMessage]) -> tuple[list[str], int]:
    """What they said about this one request, newest first, back through Tiro's questions; and how many those were."""

    said, asked = [text], 0
    for m in reversed(talk):
        if m.role == "assistant":
            if not (m.content_json or {}).get("lack"):
                break
            asked += 1
        else:
            said.append(m.content)
    return said, asked


def _when(said: list[str], today: date) -> list[dict[str, Any]]:
    """Only if they said it themselves, and read by the program."""

    for text in said:
        fact = re.sub(r"行不行|能不能|可不可以|好不好|方不方便|有没有(空|时间)", "可以", text)  # fmt: skip
        got = [i for i in rules.by_rules(fact, "meet", today)["take"] if i["kind"] in TIMES]  # fmt: skip
        if got:
            return got
        # 「元旦想一起爬山」
        if MEETING.search(text) and (days := rules.find_days(text, today)):
            wins = [{"date": d.isoformat(), "s": 9 * 60, "e": 22 * 60} for d in days]
            return [rules.clean({"kind": "time", "wins": wins}, today)]
    return []


TIMES = ("time", "block", "until")
TOGETHER = re.compile(
    r"组队|入伙|搭伙|合伙|拉.{0,8}一起做|一起(做|搞)(个|一个)?.{0,6}(项目|小程序|比赛|产品)"
)


def plan(
    session: Session, user_id: uuid.UUID, text: str, person: dict[str, Any],
    talk: list[AgentMessage], when: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]] | None:  # fmt: skip
    """A draft that always waits for its owner, or the one question that has to be answered first.
    The words the other side will read (open) are written here and shown whole before anything leaves."""

    talk = [*_from_things(session, user_id, person, talk), *talk]

    mine = [m.content for m in talk if m.role == "user"]
    said = "\n".join([*mine, text])
    matter, asked = _matter(text, talk)
    today = S.now_cn().date()
    me = names_for(session, user_id, [user_id])[user_id][0]
    called = "|".join(re.escape(n) for n in [person["name"], *S._called(person["name"])])  # fmt: skip
    myself = "|".join(re.escape(n) for n in [me, *S._called(me)])
    hand_on = re.compile(rf"^(请|约|让|叫|找)+({called}|你|TA|他|她)?|(请|让|叫|找|要|约)({called}|TA|他|她)")  # fmt: skip
    if (
        when is not None
    ):  # 「改成后天下午吧」: still the thing they had, and as they had it, on another day
        cards = [m.content_json or {} for m in talk]
        old = next((c for c in reversed(cards) if c.get("type") == S.DRAFT and c.get("who") == person["id"]), {})  # fmt: skip
        matter += [i["act"] for i in old.get("take", []) if i["kind"] == "act"]
        matter += ["匿名"] if old.get("hide") else []
    hidden = any(HIDE.search(t) for t in matter)
    tell = bool(TELL.search(text)) and not NOT_TELL.search(text)

    def shape(d: dict[str, Any], may_ask: bool) -> str | dict[str, Any]:
        p = Plan.model_validate(d)
        if p.lack and may_ask:
            return p.lack[:30]
        p.act, p.detail = hand_on.sub("", p.act), hand_on.sub("", p.detail)
        if tell:
            p.mins, p.detail, p.give = None, "", ""
            p.act = re.sub(
                rf"^(知道)?({myself})?说(?=.{{3}})", me, p.act.removeprefix("知道")
            )
            if re.search(r"听(我|TA|他|她)|分钟|聊(聊|几句)", p.act) and not re.search(r"听我|分钟|聊", said):  # fmt: skip
                raise ValueError("a message turned into a request")
        p.act = re.sub(r"^(这|下)?(个)?(周末|周[一二三四五六日天]|今天|明天|后天|月底)(之)?前", "", p.act)  # fmt: skip
        if p.mins and re.search(r"[吃喝]|饭|看展|电影|爬山|散步|逛|唱歌|打球", p.act) and not _said_mins(p.mins, said):  # fmt: skip
            p.mins = None  # nobody times a meal
        if "我" in p.detail and not _theirs(p.detail, said):
            p.detail = ""  # Tiro's own idea: who does what to whom must not be readable both ways
        # 「问我几个问题」 is theirs to do; 「问小满……」 is an order to Tiro
        if re.search(called, p.act + p.detail) or re.match(r"(帮我|去)*(问(?!我)|告诉(TA|他|她))", p.act):  # fmt: skip
            raise ValueError("speaks of them, not to them")
        if not 6 <= len(p.open) <= 160:
            raise ValueError("no words to send")
        for m in re.finditer(
            r"[订定买备带留占选做改写练试][好完过了]|[吃喝看][过了]", p.open
        ):
            if (
                m.group(0) if m.group(0)[0] in "吃喝看" else m.group(0)[0]
            ) not in said:  # 「我订了位置」: they never said so
                raise ValueError("made up something they did")
        for made in re.findall(
            r"我(?:来|去)?([订买请带])|(有点事|有个事|临时有)", p.open
        ):
            if not any(x and x in said for x in made):  # 「我订个位置」「我有点事」
                raise ValueError("promises or excuses they never gave")
        bare = re.sub(r"[^\w]|一起|[你我您]", "", p.act)
        if not any(bare[k : k + 2] in said for k in range(len(bare) - 1)):
            if may_ask:  # nothing they said: the matter itself is missing
                return "想让TA做什么？"
            raise ValueError("a matter they never named")
        if re.search(rf"({called}|他|她|TA)借(了|走)?(了)?我", said) and re.search(r"我(上次|之前)?(跟|向)?(你|您)?借(了|走)?(你|您)的", p.open):  # fmt: skip
            raise ValueError("who lent it to whom is turned around")
        if hidden and not p.hide:
            raise ValueError("they asked not to be named")
        if p.hide:
            if re.search(r"是我|是谁|名字", p.detail):
                p.detail = ""
            if re.search(rf"{myself}|别说是我|先别说|不能说是谁", p.open + p.act + p.detail):  # fmt: skip
                raise ValueError("gives the name away")
        if len(p.give) > 20 or re.search(r"请(你|您|客)|还钱|转账|红包|\d+\s*(元|块)", p.give):  # fmt: skip
            p.give = ""
        items, by = [], []
        for raw, own in (
            ({"kind": "act", "act": p.act, "still": tell, "tell": tell}, _theirs(p.act, said)),
            ({"kind": "detail", "text": p.detail}, _theirs(p.detail, said)),
            ({"kind": "last", "mins": p.mins}, bool(p.mins) and _said_mins(p.mins or 0, said)),
        ):  # fmt: skip
            try:
                items.append(rules.clean(raw, today))
                by.append("me" if own else "tiro")
                if raw["kind"] == "act" and not p.mins and (tell or not re.search(r"陪|一起|见|[来去吃喝看逛玩]|饭|爬山|散步|唱歌|打球", p.act)):  # fmt: skip
                    items[-1]["still"] = True  # takes nobody's time: none is named
            except ValueError, KeyError, TypeError:
                if raw["kind"] == "act":
                    raise ValueError("nothing to ask for") from None
        keep = [c.strip() for k in p.keep if L.based(k, said) for c in ([k] if len(k) <= 18 else re.split(r"[，。！？,!?；;…]+", k)) if len(c.strip()) >= 2]  # fmt: skip
        # what is being asked is no secret; what they fear comes first
        keep = [k for k in keep if re.search(r"怕|担心", k) or not _theirs(p.act, k)]
        keep.sort(key=lambda k: not re.search(r"怕|担心|不好意思", k))
        keep = list(dict.fromkeys(keep))[:5]
        if any(_theirs(k, v) for k in keep for v in (p.act, p.detail, p.open, p.give)):
            raise ValueError("carries what was to stay")
        out = f"{p.open}{p.detail}{p.give}"
        # the same thing in other words: 「怕又吵起来」 for 「怕饭桌上接着吵」
        inside = {m for t in [*p.keep, *mine, text] for m in _HEART.findall(t)}
        if any(m in out for m in inside):
            raise ValueError("carries a feeling that was to stay")
        if _AVOID.search(out) and not _AVOID.search(
            said
        ):  # to say what not to mention is to mention it
            raise ValueError("names what they never asked to leave out")
        return {"take": items, "by": by, "keep": keep, "open": p.open, "give": p.give, "hide": p.hide}  # fmt: skip

    def ask(note: str, may_ask: bool = False) -> str | dict[str, Any]:
        return L.model(
            PLAN_PROMPT.format(me=me, name=person["name"], plain=L.PLAIN),
            f"{_script(talk, heard=False)}我：{text}{note}",
            timeout=14, heat=0.3, size=500, shape=lambda d: shape(d, may_ask),
        )  # fmt: skip

    # what Tiro was told to do is no favour: 「帮我问问阿青」
    thing = re.sub(r"帮我(去)?(再)?(问|约|跟|和|找|说)", "", "，".join(matter))
    if MEETING.search(thing) and not (hidden or FAVOUR.search(thing) or TOGETHER.search(thing)):  # fmt: skip
        got = _need(me, person, matter, said, f"{_script(talk, heard=False)}我：{text}")  # fmt: skip
        L.bill(session, user_id)
        if got:
            times = _when(matter, today) if when is None else when
            at = "、".join(rules.win_words(w, today) for w in calendar.wins_of(times))
            what = got["act"]["act"]
            line = f"{at}{what}" if what[0] == "回" else f"{at}一起{what}"
            return "", _drafted(
                session, user_id, person, text, mine, [got["act"], *times], ["me"] * (1 + len(times)),
                open=line, give="", hide=False, keep=[{"text": k} for k in got["keep"]],
                rel=got["rel"], avoid=got["avoid"],
            )  # fmt: skip
    try:
        if (
            when is not None or asked >= 2
        ):  # changing one that was already written, or asked enough
            got = ask(
                "\n（不再问我了，用现有的整理。之前写的都还没发出去，对方没看过，重新写一份完整的。）"
            )
        else:
            known = tell or _plain_who(person["name"], said) or SMALL.search("，".join(matter)) or any(_RELATION.search(m.content) for m in talk if m.role == "assistant") or _known(session, user_id, [person]) != NOTHING  # fmt: skip
            got = ask("\n（两个人的关系不用问。）" if known else "", may_ask=True)
            if known and isinstance(got, str) and _RELATION.search(got):
                got = ask("\n（不再问我了，用现有的整理。）")
    except Exception:
        logger.warning("no plan from the talk", exc_info=True)
        return None
    finally:
        L.bill(session, user_id)
    if isinstance(got, str):
        got = re.sub(r"是我的?(?=什么人)", "是你", got)  # 「林一是我的什么人？」
        return got, {"need": person["id"], "lack": True}
    items, by = got["take"], got["by"]
    # 「告诉妈妈我明天晚点到」: the day is part of the message, not a time to agree on
    times = [] if tell else _when(matter, today) if when is None else when
    items += times
    by += ["me"] * len(times)
    for item in items:
        if (
            item["kind"] == "last"
        ):  # somebody's help takes that long; nobody stays for it
            item["text"] = f"大概{rules.label(item, today).removeprefix('待').removesuffix('左右')}"  # fmt: skip
    return "", _drafted(
        session, user_id, person, text, mine, items, by,
        mode="team" if TOGETHER.search("，".join(matter)) else "meet",
        open=got["open"], give=got["give"], hide=got["hide"],
        keep=[{"text": k[:40]} for k in got["keep"]],
    )  # fmt: skip


def _drafted(
    session: Session, user_id: uuid.UUID, person: dict[str, Any], text: str, mine: list[str],
    items: list[dict[str, Any]], by: list[str], **more: Any,
) -> dict[str, Any]:  # fmt: skip
    today = S.now_cn().date()
    who = uuid.UUID(person["id"])
    # 「明天路演」: no use after that
    ahead = [d for t in mine for d in rules.find_days(t, today) if d >= today]
    had = calendar.clash(session, user_id, calendar.wins_of(items), today)
    return {
        "type": S.DRAFT, "status": "draft", "who": person["id"], "name": person["name"],
        "mode": "meet", "take": items, "by": by, "bump_id": None, **more,
        # what of this sentence stays is on their own screen
        **({"lamps": [_lamp(text)]} if any(k["text"] in text for k in more["keep"]) else {}),
        "known": who in S.known_ids(session, user_id),
        "waits": "clash" if had else "unsure" if _unsure(text) else "plan",
        **({"clash": f"你{had}"} if had else {}),
        "before": min(ahead).isoformat() if ahead else None,
    }  # fmt: skip


def _theirs(v: str, said: str) -> bool:
    """In their own words, not only the same characters. In doubt it is marked as Tiro's."""

    v = re.sub(r"[^\w\u4e00-\u9fff]", "", v)
    pairs = [v[i : i + 2] for i in range(len(v) - 1)]
    return bool(pairs) and sum(p in said for p in pairs) / len(pairs) >= 0.6


def _said_mins(mins: int, said: str) -> bool:
    """The number is theirs, not a guess."""

    words = {15: "一刻钟", 30: "半小时|半个小时|半个钟", 60: "一小时|一个小时|1小时|1个小时", 120: "两小时|两个小时|2小时|2个小时"}  # fmt: skip
    n = "十" if mins == 10 else "二十" if mins == 20 else "五" if mins == 5 else "十五" if mins == 15 else str(mins)  # fmt: skip
    return bool(re.search(rf"(?<!\d)({mins}|{n})\s*分|{words.get(mins, '(?!)')}", said))


# 「想约个人吃饭」「想请人帮个忙」 say what but not who: ask that one thing, then carry on from the name
_START = (
    ("meet", "想约谁？哪天？", re.compile(r"^(?:我)?想?(?:要)?约个?人(?:一起)?([\u4e00-\u9fff]{2,6})$")),
    ("help", "找谁？帮什么忙？", re.compile(r"^(?:我)?想?(?:要)?(?:请|找|让)个?人帮(?:我)?个?忙()$")),
    ("word", "跟谁说？什么事？", re.compile(r"^有(?:句|些)?话不知道怎么跟 ?(?:TA|他|她|人) ?(?:说|开口)()$", re.I)),
)  # fmt: skip


def _start(text: str) -> tuple[str, dict[str, Any]] | None:
    bare = re.sub(r"[\s，,。.！!？?~～]+$", "", text)
    for kind, ask, rx in _START:
        if m := rx.search(bare):
            return ask, {"start": kind, "do": m[1]}
    return None


def _carried(start: dict[str, Any], name: str, text: str) -> str:
    """The name they answered with, put back into what they first wanted."""

    text = re.sub(r"^(就|是|就是|找|约)(?=" + re.escape(name) + ")", "", text)
    if start["start"] == "word":
        return f"有句话想跟{name}说，{text}"
    if start["start"] == "help":
        return f"想{text}" if re.match(r"跟|让|请|问|向|找", text) else f"想请{name}帮忙，{text}"  # fmt: skip
    rest = text.replace(name, "", 1).strip("，,。 ")
    return f"想约{name}{start['do']}" + (f"，{rest}" if rest else "")


# 「要我去问问 Ice 这会儿有没有空？」 in Tiro's own words, and the yes that follows
OFFER = re.compile(
    r"(?:要不要|用不用|需不需要|要|让|需要)我(?:现在|这就|先|也|再|帮你|替你|去)*"
    r"((?:问|约|叫|喊|找|跟|和|给|带).*)"
)
_YES = (
    r"嗯+|好+|行+|可以|要|对|是|成|当然|没问题|ok|麻烦你?了?|就这样|(?:那|就|你|快|先|帮我|替我|去)*(?:问问|问|约|去)(?:一下|一声)?(?:他|她|TA)?|(?:那|就|是)*(?:他|她|TA)"
)
YES = re.compile(rf"^(?:(?:{_YES})(?:[的啊呀吧呢啦了哦嘞]|[，,。.！!~～\s])*)+$", re.I)


NOT_THEM = re.compile(
    r"^(不|别)|不(想|要|用|找|问|约|是|行)|别(找|问|约)|(?<!有)没|换(个|一)|别人|别的|其他|其它|除了"
)
SOMEONE_ELSE = re.compile(r"(找|约|问|叫|喊|跟|和)(个|一个)?(别人|别的|其他|其它)|换(个|一个)人")
# 「帮我找TA吧」 names no one new: the one Tiro just offered to ask
TAKES_UP = re.compile(r"(找|约|问|叫|喊|跟|和)(一下|一声)?(他|她|TA)", re.I)
WHEN_ONLY = re.compile(r"周末|怎么样|行吗|行|好|[的啊呀了]")
# 「帮我找个人聊聊」 asks for company, not for a skill
SEEKS = re.compile(
    r"(找|约|叫|喊)(一)?(个|位|几个)?(人|朋友|同学|伴)|有没有(人|谁)|有谁|谁(能|可以|有空|想|来)"
)
COMPANY = re.compile(
    r"聊|说(说)?话|讲话|陪|吃|饭|喝|玩|逛|电影|散步|走走|看展|打球|唱歌|出去|见(个)?面|一起"
)
SKILL = re.compile(r"会(?!儿|不会)|懂|擅长|专业|队友|合作|项目|比赛")


def _takes_up(text: str) -> bool:
    """「就约今晚吧」「帮我找TA吧」: a yes that says more than yes."""

    if NOT_THEM.search(text) or FEEL.search(text) or TO_TIRO.search(text) or LATER.search(text) or _unsure(text):  # fmt: skip
        return False
    timed = bool(rules.find_days(text, S.now_cn().date())) or rules.find_hours(text) != (None, None)  # fmt: skip
    timed = timed or "周末" in text
    bare = len(WHEN_ONLY.sub("", _EMPTY.sub("", text))) <= 1
    return bool(TAKES_UP.search(text)) or timed and bare


def _just_spoken_of(
    session: Session, user_id: uuid.UUID, before: list[AgentMessage]
) -> list[dict[str, Any]]:
    """The one person in the last thing Tiro said, or in what they said before it."""

    for m in reversed(before[-2:]):
        if who := S.named_people(session, user_id, m.content):
            return who if len(who) == 1 else []
    return []


def _offered(
    session: Session, user_id: uuid.UUID, last: AgentMessage | None, talk: list[AgentMessage]
) -> tuple[str, list[dict[str, Any]]] | None:  # fmt: skip
    """Tiro just asked whether to go to someone: what it would do, and whom that is."""

    if last is None or last.role != "assistant" or last not in talk:
        return None
    if (last.content_json or {}).get("offer") is True:
        who = S._one(session, user_id, uuid.UUID(last.content_json["who"]))
        return str((last.content_json or {}).get("ask") or ""), [who]
    parts = re.findall(r"[^。！!？?\n]+[？?]?", last.content)
    for k, part in enumerate(parts):
        if m := OFFER.search(part):
            before = "，".join([*parts[max(0, k - 1) : k], part[: m.start()]]).strip("，, ")
            who = S.named_people(session, user_id, part) or S.named_people(session, user_id, before)  # fmt: skip
            if not who and THEM.search(part):
                who = _last_named(session, user_id, talk)
            if who:
                do = "帮我去" + re.sub(r"(好吗|行吗|吗|吧)?[？?]$", "", m[1])
                left = do
                for n in S._called(who[0]["name"]):
                    left = left.replace(n, "")
                # 「约 Ice 吃顿饭。要不要我去问问 TA？」: what for was said just before
                if len(_EMPTY.sub("", left)) <= 2 and before:
                    do = f"{before}，{do}"
                return do, who
    return None


# ---------- one sentence ----------
def turn(
    session: Session,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    seq: int,
    text: str,
    to: uuid.UUID | None = None,
) -> tuple[str, dict[str, Any]] | None:
    """What this sentence sets in motion. None: a question for the normal agent."""

    text = text.strip()
    if not text or len(text) > 400:
        return None
    before = S._user_says(session, session_id, seq)
    talk = _talk(before)
    people = S.named_people(session, user_id, text)
    if not people and not to and (got := _start(text)):
        return got
    asked = next((m.content_json or {} for m in reversed(before) if m.role == "assistant" and (m.content_json or {}).get("type") != "daily_ask"), {})  # fmt: skip
    if asked.get("start") and len(people) == 1 and not (WISH.search(text) or ORDER.search(text)):  # fmt: skip
        text = _carried(asked, people[0]["name"], text)
    if not people and to and S.can_ask(session, user_id, to):
        people = [S._one(session, user_id, to)]
        named = f"{people[0]['name']}，{text}"
    else:
        named = text
    offered = None if to else _offered(session, user_id, before[-1] if before else None, talk)  # fmt: skip
    if SOMEONE_ELSE.search(text) and not people and not to:
        return "想找谁？说个名字，我去问。", {}
    if offered and not people and YES.search(text):
        return _agreed(session, user_id, offered, before, talk)
    if offered and not people and not ANYONE.search(text) and _takes_up(text):
        return _agreed(session, user_id, offered, before, talk, more=text)
    lately = (before[-1].content_json or {}) if before else {}
    if (
        not people and not to and talk and not lately.get("same") and lately.get("type") not in (S.DRAFT, S.CARD)
        and SEEKS.search(text) and COMPANY.search(text) and not SKILL.search(text)
        and not NOT_THEM.search(text) and not JUST_LISTEN.search(text)
    ):  # fmt: skip
        # somebody was just spoken of: ask whether it is them before looking anywhere else
        them = offered[1] if offered else _just_spoken_of(session, user_id, talk)
        if len(them) == 1 and not S.open_between(session, user_id, uuid.UUID(them[0]["id"])):  # fmt: skip
            name = them[0]["name"]
            # 「帮我找个人聊聊」 with the name in it: what a yes will send Tiro to ask
            rest = re.sub(r"^(来|能|可以|有空|想|的|，|,)+", "", text[SEEKS.search(text).end() :]).strip("。！？!?吗呢吧啊 ")  # fmt: skip
            ask = f"帮我去问问{name}有没有空，我想找TA{rest if COMPANY.search(rest) else '聊聊'}"
            core = re.sub(r"^(陪|跟|和)(我|TA)|^一起", "", rest) if COMPANY.search(rest) else "聊聊"  # fmt: skip
            core = core if len(core) <= 10 and not re.search(r"[我你他她，,]", core) else ""  # fmt: skip
            gap = " " if name.isascii() else ""
            say = f"是刚说的{gap}{name}{gap}吗？要我去问问 TA 吗？"
            return say, {"offer": True, "who": them[0]["id"], "same": True, "ask": ask, "core": core, "said": text[:200]}
    anyone = not people and bool(ANYONE.search(text))
    who = people or [] if anyone else people or (offered[1] if offered else _last_named(session, user_id, talk))
    about = bool(people) or bool(THEM.search(text))
    if (
        not people and len(who) == 1
    ):  # 「帮我问问 TA 要不要见一面」: whom they mean is clear
        named = THEM.sub(who[0]["name"], named, count=1)
    musing = bool(inner.MIND.search(text) or L.GUESS.search(text) or FEEL.search(text))
    if TO_TIRO.search(text) and not about:
        musing = False  # a question for Tiro, not about someone
    if JUST_LISTEN.search(text):
        return _quiet(session, user_id, text, people, talk, say=GO_ON)
    last = next((m.content_json or {} for m in reversed(before) if m.role == "assistant"), {})  # fmt: skip
    pending = last.get("type") == S.CARD or last.get("type") == S.DRAFT and last.get("status") == "draft"  # fmt: skip
    need, lack = last.get("need"), last.get("lack")
    if need and not (QUIET.search(text) or DROP_IT.search(text) or TO_TIRO.search(text)):  # fmt: skip
        if [p["id"] for p in people] in ([], [need]) and (
            lack or not musing and not _unsure(text)
        ):
            # 「找小满做什么？」「你们是什么关系？」 was the last thing said: this is the answer
            for_whom = S._one(session, user_id, uuid.UUID(need))
            if lack and _RELATION.search(before[-1].content):
                _keep_relation(session, user_id, session_id, for_whom["name"], text)
            if got := _reach(session, user_id, text, [for_whom], talk):
                return got
    order = bool(JUST_DO.search(text) or ORDER.search(text) or PASS_ON.search(text))
    order = order or bool(WISH.search(text)) and not musing and not _unsure(text)
    order = order and not NOT_ORDER.search(text) and not anyone
    if order and pending and last.get("type") == S.DRAFT and len(_EMPTY.sub("", text)) <= 2:  # fmt: skip
        return LOOK, {}
    if order and not pending:
        if len(who) == 1:
            if got := _reach(session, user_id, text, who, talk):
                return got
            left = text
            for n in S._called(who[0]["name"]):
                left = left.replace(n, "")
            if len(_EMPTY.sub("", left)) <= 2 and not S.open_between(session, user_id, uuid.UUID(who[0]["id"])):  # fmt: skip
                return AGAIN, {"need": who[0]["id"]}
        elif talk and not people and len(_EMPTY.sub("", text)) <= 2:
            return _reach(session, user_id, text, [], talk)
    # 「你们现在是什么关系？」 was the last thing said: this is the answer
    told = (
        len(who) == 1
        and not lack
        and bool(before)
        and before[-1].role == "assistant"
        and bool(ASKED_WHO.search(before[-1].content))
        and not (inner.GO.search(text) or TO_TIRO.search(text))
    )
    if told:
        _keep_relation(session, user_id, session_id, who[0]["name"], text)
    got = None
    me = names_for(session, user_id, [user_id])[user_id][0]
    if last.get("quiet") and talk:
        # 「别分析，听我说」 holds until they really ask, or want something done
        if TO_TIRO.search(text) or inner.ADVICE.search(text) or inner.GO.search(text) or S.ACTIONABLE.search(text):  # fmt: skip
            got = judge(
                text,
                me,
                [p["name"] for p in who],
                _script(talk),
                _known(session, user_id, who),
            )
            L.bill(session, user_id)
        if got is None or got.do == "listen":
            return _quiet(session, user_id, text, people, talk)
        if got.do == "answer":
            return None
    timed = bool(rules.find_days(text, S.now_cn().date())) or rules.find_hours(text) != (None, None)  # fmt: skip
    unsure = musing or _unsure(text)
    clear = S.ACTIONABLE.search(text) and (timed or not unsure)
    # still on the one they were just talking about, though this sentence names nobody
    going_on = (
        last.get("type") == LAMP and not about and len(who) == 1 and last.get("who") == who[0]["id"]
        and bool(unsure or S.ACTIONABLE.search(text) or re.search(r"想|舍不得", text)) and not TO_TIRO.search(text)
    )  # fmt: skip
    about = about or going_on
    if told or going_on or (about or musing) and not clear and not (pending and not musing) and not (S.ANSWER.search(text) and not people):  # fmt: skip
        if not about and not told:  # about themselves: nobody to go to
            return _think(session, user_id, text, [], talk)
        if got is None:
            got = judge(
                text,
                me,
                [p["name"] for p in who],
                _script(talk),
                _known(session, user_id, who),
            )
            L.bill(session, user_id)
        if got is None and not (going_on and clear):
            return _think(session, user_id, text, who, talk) if unsure or told else None  # fmt: skip
        got = got or Judged(do="ask")
        them = [p for p in who if p["name"] == got.who]
        if _RELATION.search(got.say) and len(who) == 1 and _plain_who(who[0]["name"], text):  # fmt: skip
            got.say, them = "", who
            if got.do == "need":
                got.do = "ask"
        if got.do == "need" and got.say:
            return got.say, {"need": them[0]["id"]} if them else {}
        if got.do == "ask":
            if done := _reach(session, user_id, text, them, talk):
                return done
        elif got.do == "listen":
            worth = got.lasts and got.theirs and got.changes and got.fact
            # they said what they want to do with this person: that alone is worth offering
            if len(who) == 1 and TO_DO_WITH.search(text):
                worth, them = True, who
            # one question at a time
            free = not LATER.search(text) and not _RELATION.search(got.say)
            offer = them[0] if worth and them and free else None
            return _think(session, user_id, text, who, talk, say=got.say, offer=offer)
        else:
            return None
    heard = S.hear(
        session, user_id=user_id, session_id=session_id, seq=seq,
        text=named, sky=True,
    )  # fmt: skip
    if heard is None:
        if order and len(who) == 1:  # never 「我联系不到 TA」
            return AGAIN, {"need": who[0]["id"]}
        return _think(session, user_id, text, who, talk) if musing else None
    say, card = heard
    kind = card.get("type")
    if kind in (inner.TYPE, S.SPLIT):
        return _think(session, user_id, text, who, talk)
    if kind == S.DRAFT:
        old = last if last.get("status") == "replaced" else {}
        if card["mode"] != "peace" and not card.get("bump_id") and (lonely := card.get("who")):  # fmt: skip
            # the words themselves are written with the talk in view
            times = [i for i in card["take"] if i["kind"] in TIMES]
            person = S._one(session, user_id, uuid.UUID(lonely))
            if got := plan(
                session,
                user_id,
                text,
                person,
                talk,
                when=times if old else times or None,
            ):
                return got
        # only when something of this sentence stays here
        kept = {"lamps": [_lamp(text)]} if any(k["text"] in text for k in card["keep"]) else {}  # fmt: skip
        hide = old.get("hide") or bool(HIDE.search(text))
        return say, {**card, **kept, "hide": hide, **_ready(text, card, say)}
    return heard


def _company(
    session: Session, user_id: uuid.UUID, person: dict[str, Any], core: str, said: str, talk: list[AgentMessage]
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """「帮我找个人聊聊」 and it is them: nothing left to work out, so nothing is asked and no model is needed."""

    today = S.now_cn().date()
    times = _when([said], today)
    at = "、".join(rules.win_words(w, today) for w in calendar.wins_of(times)) or "这两天"  # fmt: skip
    both = core if re.match(r"聊|说|讲", core) else f"一起{core}"
    act = rules.clean({"kind": "act", "act": f"一起{core}"}, today)
    mine = [m.content for m in talk if m.role == "user"]
    return "", _drafted(
        session, user_id, person, said, mine, [act, *times], ["me"] * (1 + len(times)),
        open=f"{at}有空吗？想找你{both}。", give="", hide=False, keep=[], mode="meet",
    )  # fmt: skip


def _agreed(
    session: Session, user_id: uuid.UUID, offered: tuple[str, list[dict[str, Any]]],
    before: list[AgentMessage], talk: list[AgentMessage], more: str = "",
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """「可以」 to Tiro's own offer: that very thing gets written, for them to look at."""

    text, who = offered
    if len(who) == 1 and S.open_between(session, user_id, uuid.UUID(who[0]["id"])):
        return f"上一件事还没说完，先等{who[0]['name']}回话。", {}
    taken = before[-1]
    card = taken.content_json or {}
    if len(who) == 1 and card.get("same") and card.get("core") and not more:
        S._patch(session, taken, offer="taken")
        return _company(session, user_id, who[0], card["core"], card["said"], talk)
    if not text:  # the offer under an answer: about what they said before it
        k = next((k for k in range(len(talk) - 1, -1, -1) if talk[k].role == "user"), None)  # fmt: skip
        if k is None:
            return AGAIN, {"need": who[0]["id"]}
        text, talk = talk[k].content, talk[:k]
    if more:
        text = f"{text}，{more}"
    got = _reach(session, user_id, text, who, talk)
    if got is None:
        return AGAIN, {"need": who[0]["id"]}
    if (taken.content_json or {}).get("offer") is True:
        S._patch(session, taken, offer="taken")
    return got


def _reach(
    session: Session, user_id: uuid.UUID, text: str, who: list[dict[str, Any]],
    talk: list[AgentMessage],
) -> tuple[str, dict[str, Any]] | None:  # fmt: skip
    """They want it asked: a draft, or the one thing that is missing. None: something is open between the two."""

    if len(who) != 1:
        return "想问谁？说个名字，或者点一下上面的人。", {}
    if S.open_between(session, user_id, uuid.UUID(who[0]["id"])):
        return None
    return plan(session, user_id, text, who[0], talk)


def _last_named(session: Session, user_id: uuid.UUID, talk: list[AgentMessage]) -> list[dict[str, Any]]:  # fmt: skip
    """「他」: the one spoken of last in this talk."""

    for m in reversed(talk):
        if m.role == "user" and (who := S.named_people(session, user_id, m.content)):
            return who if len(who) == 1 else []
    return []


def _ready(text: str, card: dict[str, Any], say: str) -> dict[str, Any]:
    """Why it waits. It always waits: only its owner lets it go."""

    kinds = {i["kind"] for i in card["take"]}
    if not card.get("bump_id") and card["mode"] == "meet" and not kinds - {"want"}:
        if not re.search(r"见(一|个|上)*面|见见|见一见", text):
            return {"lacks": "act"}
        return {"waits": "unsure" if _unsure(text) else "ok"}
    clash = "别撞了" in say
    if clash:
        return {"waits": "clash", "clash": say.rsplit("\n", 1)[-1].removesuffix("，别撞了。")}  # fmt: skip
    if _unsure(text):
        return {"waits": "unsure"}
    return {"waits": "ok"}


def _draft(
    session: Session, user_id: uuid.UUID, message_id: uuid.UUID
) -> tuple[AgentMessage, dict[str, Any]]:
    message = session.get(AgentMessage, message_id)
    chat = session.get(AgentSession, message.session_id) if message else None
    if message is None or chat is None or chat.owner_id != user_id:
        raise S.BumpError("BUMP_DRAFT_NOT_FOUND", "没有找到这件事", 404)
    return message, dict(message.content_json or {})


def go(
    session: Session, *, user_id: uuid.UUID, message_id: uuid.UUID,
    drop: list[int] | None = None, words: str = "", give: bool = False,
) -> AgentBump:  # fmt: skip
    """It leaves, signed, in the words its owner saw or changed (words). give: they offer that in return too."""

    message, cj = _draft(session, user_id, message_id)
    if cj.get("lacks"):
        raise S.BumpError("BUMP_EMPTY", "还没说要问什么", 422)
    fresh = not cj.get("bump_id")
    out = ""
    if cj.get("open"):
        out = " ".join(words.split()) or cj["open"]
        if out != cj["open"] and cj.get("status") == "draft":
            me = names_for(session, user_id, [user_id])[user_id][0]
            if MEETING.search(out) and not FAVOUR.search(out) and (got := _need(me, {"name": cj["name"]}, [out], out, f"我：{out}")):  # fmt: skip
                L.bill(session, user_id)  # something else to do: the list says so too
                cj["take"] = [
                    got["act"] if i["kind"] == "act" else i for i in cj["take"]
                ]
                S._patch(session, message, take=cj["take"])
            # changed the day in the words: then that is the day
            if times := _when([out], S.now_cn().date()):
                rest = [(i, b) for i, b in zip(cj["take"], cj["by"], strict=True) if i["kind"] not in TIMES]  # fmt: skip
                S._patch(
                    session, message, take=[i for i, _ in rest] + times,
                    by=[b for _, b in rest] + ["me"] * len(times),
                )  # fmt: skip
        if give and cj.get("give") and cj["give"] not in out:
            out = f"{out.rstrip('。')}。{cj['give'].rstrip('。')}。"
        if cj.get("hide"):
            me = names_for(session, user_id, [user_id])[user_id][0]
            if any(n in out for n in [me, *S._called(me)]):
                raise S.BumpError("BUMP_NAMED", "这句话里有你的名字，去掉再问", 422)
    bump = S.send_draft(
        session, user_id=user_id, message_id=message_id, drop=[] if out else drop or [], carry=[],
        blind=cj.get("mode") != "peace" and bool(cj.get("hide")), auto=True, words=out,
    )  # fmt: skip
    if fresh and bump.status == "INVITED" and bump.sender_id == user_id:
        meet(session, bump, planned=bool(cj.get("open")), before=cj.get("before"))
        if out:
            from app.bump.retell import retell  # it builds on this module's neighbours

            retell(
                session, bump, rel=cj.get("rel") or "", avoid=cj.get("avoid") or [],
                keep=[k["text"] for k in cj["keep"]],
            )  # fmt: skip
            session.refresh(bump)
    return bump


def hold(session: Session, *, user_id: uuid.UUID, message_id: uuid.UUID) -> None:
    """「先不问」. Nothing left, so nobody has to be told."""

    S.cancel_draft(session, user_id=user_id, message_id=message_id)


def blow_out(
    session: Session, *, user_id: uuid.UUID, message_id: uuid.UUID, index: int
) -> None:
    message, cj = _draft(session, user_id, message_id)
    lamps = [dict(x) for x in cj.get("lamps") or []]
    # a card shows all it holds as one: older ones had it in pieces
    if index == 0:
        S._patch(session, message, lamps=[{**x, "out": True} for x in lamps])
    session.commit()


# ---------- the other person's Tiro ----------
def _busy(session: Session, user_id: uuid.UUID, today: date) -> list[dict[str, Any]]:
    """What is already in this person's calendar, as time that is taken."""

    wins = []
    for item in calendar.listing(session, user_id, today):
        away = (date.fromisoformat(item["date"]) - today).days
        if not 0 <= away <= 14:
            continue
        s, e = rules.span(item) or (0, 24 * 60)
        wins.append({"date": item["date"], "s": s, "e": min(24 * 60, e)})
    return wins


def _suggest(taken: list[dict[str, Any]], now: datetime, before: str | None = None) -> dict[str, Any] | None:  # fmt: skip
    """Nobody named a time: the first evening or weekend afternoon that is free for both.
    before: the day it is needed for; then the first hour that still helps."""

    today = now.date()
    wins = []
    if before:
        last = date.fromisoformat(before)
        soon = (now.hour * 60 + now.minute + 59) // 30 * 30
        for i in range((last - today).days + 1):
            day = today + timedelta(days=i)
            s = max(9 * 60, soon) if i == 0 else 9 * 60
            wins.append((day, s, 12 * 60 if day == last and i else 22 * 60))
    for i in range(1, 8):
        day = today + timedelta(days=i)
        s, e = (14 * 60, 21 * 60) if day.weekday() >= 5 else (18 * 60 + 30, 22 * 60)
        wins.append((day, s, e))
    for day, s, e in wins:
        for w in sorted((w for w in taken if w["date"] == day.isoformat()), key=lambda w: w["s"]):  # fmt: skip
            if w["s"] - s >= 45:
                e = min(e, w["s"])
                break
            s = max(s, w["e"])
        if e - s >= 45:
            win = {"date": day.isoformat(), "s": s, "e": e}
            return rules.clean({"kind": "time", "wins": [win]}, today)
    return None


def meet(
    session: Session, bump: AgentBump, planned: bool = False, before: str | None = None,
) -> None:  # fmt: skip
    """The recipient's Tiro takes the matter in: it puts what their calendar rules out next to it, and names a time
    when the asker named none. This never goes back to the asker; only the outcome does."""

    if bump.recipient_items:
        return
    now = S.now_cn()
    theirs = _busy(session, bump.recipient_id, now.date())
    items: list[dict[str, Any]] = []
    if match.has_time(bump.sender_items):
        asked = calendar.wins_of(bump.sender_items)
        hit = [w for w in theirs if any(a["date"] == w["date"] and a["s"] < w["e"] and a["e"] > w["s"] for a in asked)]  # fmt: skip
        if hit:
            items.append(rules.clean({"kind": "block", "wins": hit[:8]}, now.date()))
            if not _fits(bump.mode, bump.sender_items, items, now)["ok"]:
                items = []  # taken all day: they hear of it and decide themselves
    elif bump.mode == "meet" and (
        not _fits(bump.mode, bump.sender_items, [], now)["ok"]
        or (planned and not any(i.get("still") for i in bump.sender_items))
    ):
        mine = _busy(session, bump.sender_id, now.date())
        if when := _suggest(theirs + mine, now, before):
            items.append(when)
    if items:
        bump.recipient_items = items
        session.add(bump)
        session.commit()
        session.refresh(bump)


def _fits(mode: str, a: list[Any], b: list[Any], now: datetime) -> dict[str, Any]:
    yes = rules.clean({"kind": "peace" if mode == "peace" else "yes"}, now.date())
    return match.bump(mode, a, L.merge([yes], b), now)


def proposal(bump: AgentBump, user_id: uuid.UUID) -> dict[str, Any] | None:
    """What a yes would settle, shown before the yes."""

    if bump.status != "INVITED" or bump.recipient_id != user_id:
        return None
    result = _fits(bump.mode, bump.sender_items, bump.recipient_items, S.now_cn())
    return result if result["ok"] else None


# ---------- everything on the screen ----------
def _recent(session: Session, user_id: uuid.UUID) -> list[AgentMessage]:
    return list(
        session.exec(
            select(AgentMessage)
            .join(AgentSession, col(AgentSession.id) == col(AgentMessage.session_id))
            .where(
                AgentSession.owner_id == user_id,
                AgentMessage.role == "assistant",
                col(AgentMessage.created_at) > utc_now() - LAMP_DAYS,
            )
            .order_by(col(AgentMessage.created_at).desc(), col(AgentMessage.seq).desc())
            .limit(600)
        ).all()
    )


def _lamps(messages: list[AgentMessage]) -> list[dict[str, Any]]:
    """What was on their mind, one for each time, as it was said."""

    out: list[dict[str, Any]] = []
    for m in messages:
        cj = m.content_json or {}
        parts = [x for x in cj.get("lamps") or [] if not x.get("out")]
        if not parts:
            continue
        text = "，".join(x["t"] for x in parts)
        if any(o["t"] == text for o in out):
            continue
        out.append({
            "id": f"{m.id}:0", "m": str(m.id), "i": 0, "t": text, "k": parts[0]["k"],
            "at": S._aware(m.created_at).isoformat(), "who": cj.get("who") or None, "name": cj.get("name") or None,
        })  # fmt: skip
    return out[:MAX_LAMPS]


def _people(
    session: Session, user_id: uuid.UUID, moves: list[AgentBump]
) -> list[dict[str, Any]]:
    """Known people. A line only where both nodded; nothing here says who asked or thought of whom."""

    ids = S.known_ids(session, user_id)
    met: dict[uuid.UUID, None] = {}
    for b in moves:
        if b.status == "AGREED":
            met.setdefault(S._peer(b, user_id))
    # an order that means nothing: by id, except that people already met come first
    first = [i for i in met if i in ids]
    rest = sorted(ids - set(first), key=lambda i: uuid.uuid5(user_id, str(i)).hex)
    # someone asked by me must be on the screen for the light to have somewhere to go
    asked = [
        S._peer(b, user_id)
        for b in moves
        if b.status in S.OPEN and not S.veiled(b, user_id)
    ]
    order = list(dict.fromkeys([*first[:6], *asked, *rest]))[:MAX_PEOPLE]
    if not order:
        return []
    names = names_for(session, user_id, order)
    faces = avatars_for(session, user_id, order)
    return [
        {"id": str(i), "name": names[i][0], "avatar": str(faces[i]) if faces.get(i) else None, "line": i in met}
        for i in order if i in names
    ]  # fmt: skip


def state(session: Session, user_id: uuid.UUID) -> dict[str, Any]:
    messages = _recent(session, user_id)
    rows = list(
        session.exec(
            select(AgentBump)
            .where(
                (col(AgentBump.sender_id) == user_id)
                | (col(AgentBump.recipient_id) == user_id)
            )
            .order_by(col(AgentBump.updated_at).desc())
            .limit(40)
        ).all()
    )
    hidden = hidden_author_ids(session, user_id) if rows else set()
    rows = [b for b in rows if S._peer(b, user_id) not in hidden]
    since = utc_now() - S.TTL
    moves = []
    told = {
        str(cj["bump_id"]): cj["told"]
        for m in messages
        if (cj := m.content_json or {}).get("told")
    }
    for b in rows:
        if S._aware(b.updated_at) < since - S.TTL:
            continue
        v = S.view(session, b, user_id)
        if b.recipient_id == user_id and str(b.id) in told:
            v["told"] = told[str(b.id)]  # by their own Tiro; nobody else gets to see it
        plan = proposal(b, user_id)
        if v["tell"]:
            plan = None
        if plan and not v["veiled"]:
            v["plan"] = S.rules.seen(plan, v["peer"]["name"], "你")["line"]
        elif plan and plan.get("date"):
            v["plan_when"] = plan["line"].split("，")[0]
        moves.append(v)
        if len(moves) == MAX_MOVES:
            break
    cards = []
    latest = messages[0] if messages else None
    for m in messages[:12]:
        cj = m.content_json or {}
        if cj.get("type") == S.DRAFT and cj.get("status") == "draft":
            if m is latest or S._aware(m.created_at) > utc_now() - timedelta(minutes=10):  # fmt: skip
                cards.append({"m": str(m.id), **{k: cj.get(k) for k in ("who", "name", "mode", "bump_id", "known", "waits", "by", "lacks", "clash")}, "open": cj.get("open") or "", "give": cj.get("give") or "", "hide": bool(cj.get("hide")), "avoid": cj.get("avoid") or [], "take": [i["text"] for i in cj["take"] if i["kind"] not in ("want", "yes") or cj.get("by")], "keep": [k["text"] for k in cj["keep"]]})  # fmt: skip
    return {
        "now": utc_now().isoformat(), "lamps": _lamps(messages),
        "people": _people(session, user_id, rows), "moves": moves, "hand": cards[:1],
    }  # fmt: skip
