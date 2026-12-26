"""What Tiro keeps, and the words that control it.

Worth keeping (the test, taken from the product notes): will it stay true, will
it be needed again, would it change a decision made for this person. So: who
they are, important relationships, long-term goals and running projects, stable
preferences and limits, explicit decisions, promises and corrections. Not kept:
one-off states, details of a single task, small talk, guesses about others,
passwords, codes and card numbers.

「记住…」「这个别记」「你记住了我什么」「把关于…的记忆删掉」「以后都…」 are handled here
directly, without a model: what the user marks explicitly always wins.
"""

import re
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID

from sqlmodel import Session, col, select

from app.agent.memory import decide_memory_proposal, propose_memory
from app.agent.models import (
    AgentMessage,
    MemoryItem,
    MemoryProposal,
    SearchEmbedding,
    utc_now,
)
from app.agent.sensitive import sensitive_kind

EXPLICIT = "USER_EXPLICIT"
MEMORY_RULES = (
    "只在同时满足三点时调用：这件事会持续成立；以后还会用到；会影响你替用户做的决定。"
    "该记：身份、重要的人和关系、长期目标、正在推进的项目、稳定的偏好和约束、明确的决定和承诺、对以前说法的纠正。"
    "不该记：今天的状态、一次性任务的细节、闲聊、你的推测、对别人的猜测、密码验证码和卡号。"
    'content 写成 {"text": "一句话，不超过 40 字"}，每次只写一件事。'
    "和已有记忆说的是同一件事但内容变了，把旧记忆的 id 放进 replaces，不要重复记。"
)

CREDENTIAL = re.compile(
    r"密码|口令|验证码|银行卡|卡号|信用卡|身份证|护照号|sk-\w|\d{8,}|(?<!\d)\d{6}(?!\d)"
)
ONCE = re.compile(
    r"今天|今晚|刚才|刚刚|这会儿|明天|明晚|后天|\d+点|[一二三四五六七八九十]点|(^|我)好(累|困|饿|烦)"
)
GUESS = re.compile(r"是不是|会不会|估计|难道|好像|觉得(他|她|TA)")

_LIST = re.compile(
    r"(你|都)?(现在)?(都)?(记住|记得|记)了?(我|关于我)的?(什么|哪些|啥)|(看看|列出).{0,6}(你|我)的?.{0,4}记忆"
)
# the whole message, and about 记忆: 「把这段话里关于实习的内容删掉」 is an edit
_DROP = re.compile(
    r"^(?:请|帮我|你)?把?(?:关于|有关)([^，。！？,!?]{1,20}?)的(?:那条|这条)?记忆(?:都|全|全都)?(?:删掉|删了|删除|清掉|忘掉|忘了)[吧。！!]*$"
    r"|^(?:请|帮我|你)?(?:删掉|删除|清掉|忘掉|忘了)(?:关于|有关)([^，。！？,!?]{1,20}?)的(?:记忆|事)[吧。！!]*$"
)
_SKIP = re.compile(
    r"^(?:这个|这条|这事|这件事|刚才(?:那个|说的|那条)?)?(?:别|不要|不用|先别)记(?:住|下来|了|这个|着)?[。！!]?$"
)
_KEEP = re.compile(
    r"^(?:请|帮我|你)?(?:记住|记一下|记下来|记下|记着)(?:这个|这条|这件事|一下)?[：:，,\s]*(.*)$",
    re.S,
)
_ALWAYS = re.compile(
    r"^(?:你)?以后(?!.*(?:怎么|什么|如何|哪|呢|吗))(?:都|请|就(?!业|是|算|读|诊)|回答|回复|跟我|和我|说话)"
)
_TITLES = {"SEMANTIC": "关于你", "RELATIONSHIP": "你身边的人", "EPISODIC": "经历和决定"}


def plain(value: Any) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]", "", str(value)).casefold()


def text_of(content: dict[str, Any]) -> str:
    return str(content.get("text") or content.get("summary") or "").strip()


def noise(text: str) -> str | None:
    """Why this must not be remembered on Tiro's own initiative."""

    if CREDENTIAL.search(text):
        return "credential"
    if GUESS.search(text):
        return "guess"
    if ONCE.search(text):
        return "one_off"
    return None


def confirmed(session: Session, owner_id: UUID) -> list[MemoryItem]:
    return list(
        session.exec(
            select(MemoryItem)
            .where(
                MemoryItem.owner_id == owner_id,
                MemoryItem.confirmation_status == "CONFIRMED",
                col(MemoryItem.revoked_at).is_(None),
            )
            .order_by(col(MemoryItem.created_at).desc())
        ).all()
    )


def same(a: str, b: str) -> bool:
    """The same fact written twice (not two facts of the same kind). A changed
    number or a negation makes it a different statement."""

    x, y = plain(a), plain(b)
    if not x or not y:
        return False
    if x == y:
        return True
    if re.findall(r"\d+", x) != re.findall(r"\d+", y):
        return False
    if bool(re.search("不|没|别", x)) != bool(re.search("不|没|别", y)):
        return False
    return min(len(x), len(y)) >= 6 and SequenceMatcher(None, x, y).ratio() >= 0.92


def forget(session: Session, items: list[MemoryItem]) -> None:
    for item in items:
        item.revoked_at = utc_now()
        item.confirmation_status = "REVOKED"
        item.version += 1
        session.add(item)
        for row in session.exec(
            select(SearchEmbedding).where(
                SearchEmbedding.resource_type == "MEMORY",
                SearchEmbedding.resource_id == item.id,
            )
        ).all():
            session.delete(row)


def _previous_user_text(session: Session, session_id: UUID, seq: int) -> str:
    row = session.exec(
        select(AgentMessage)
        .where(
            AgentMessage.session_id == session_id,
            AgentMessage.role == "user",
            AgentMessage.seq < seq,
        )
        .order_by(col(AgentMessage.seq).desc())
    ).first()
    return row.content.strip() if row else ""


def _keep(session: Session, owner_id: UUID, message: AgentMessage, text: str) -> str:
    text = " ".join(text.split()).rstrip("。！!")[:200]
    if CREDENTIAL.search(text) or sensitive_kind(text):
        return "这个我不记。密码、证件号和很私密的信息，别放在我这儿。"
    known = confirmed(session, owner_id)
    if any(same(text, text_of(m.content)) for m in known):
        return "这个我记着呢。"
    kind = (
        "RELATIONSHIP"
        if re.search(r"朋友|同学|室友|对象|女友|男友|爸|妈|老师|同事|队友", text)
        else "SEMANTIC"
    )
    proposal = propose_memory(
        session, owner_id=owner_id, memory_type=kind, content={"text": text},
        source_type=EXPLICIT, source_id=message.id, confidence=1,
        session_id=message.session_id, run_id=message.run_id,
    )  # fmt: skip
    decide_memory_proposal(session, proposal=proposal, owner_id=owner_id, approved=True)
    return f"记住了：{text}。"


def command(session: Session, owner_id: UUID, message: AgentMessage) -> str | None:
    """The reply when the message is one of the memory commands, else None."""

    text = message.content.strip()
    if not text or len(text) > 240 or text.startswith("【"):
        return None
    if _LIST.search(text) and len(text) <= 24:
        known = confirmed(session, owner_id)
        if not known:
            return "还没有。你说「记住」，我就记下来。"
        lines: list[str] = []
        for kind, title in _TITLES.items():
            rows = [text_of(m.content) for m in known if m.memory_type == kind]
            rows = [r for r in rows if r]
            if rows:
                lines += [f"{title}：", *(f"- {r[:80]}" for r in rows[:12]), ""]
        return "\n".join([*lines, "哪条不对，直接说「把关于……的记忆删掉」。"])
    got = _DROP.search(text)
    if got:
        topic = plain(got.group(1) or got.group(2) or "")
        hit = [
            m
            for m in confirmed(session, owner_id)
            if topic and topic in plain(text_of(m.content))
        ]
        if not hit:
            return "我这儿没有关于这个的记忆。"
        said = "；".join(text_of(m.content)[:40] for m in hit[:5])
        forget(session, hit)
        return f"删掉了 {len(hit)} 条：{said}。"
    if _SKIP.search(text):
        since = list(
            session.exec(
                select(MemoryProposal).where(
                    MemoryProposal.owner_id == owner_id,
                    MemoryProposal.session_id == message.session_id,
                    MemoryProposal.status == "PENDING",
                    MemoryProposal.proposal_type != "PROFILE_PATCH",
                )
            ).all()
        )
        for proposal in since:
            proposal.status = "REJECTED"
            proposal.decided_at = utc_now()
            session.add(proposal)
        last = _previous_user_text(session, message.session_id, message.seq)
        forget(session, [
            m for m in confirmed(session, owner_id)
            if m.source_type == EXPLICIT and last and text_of(m.content) in last
        ])  # fmt: skip
        return "好，这个不记。"
    if _ALWAYS.search(text) and len(text) <= 60 and not re.search("[?？吗]", text):
        return _keep(session, owner_id, message, text)
    got = _KEEP.match(text)
    if got and re.match(r"我.{0,6}(做过|擅长|熟悉|从事)", got.group(1).strip()):
        return None  # a line for the profile: the card flow asks before saving
    if got and not re.search(r"[?？]|了?吗[。]?$", text):
        what = got.group(1).strip() or _previous_user_text(
            session, message.session_id, message.seq
        )
        return _keep(session, owner_id, message, what) if what else "要我记什么？"
    return None


def tidy_all(session: Session) -> int:
    """Daily: the same fact confirmed twice keeps the newer wording."""

    rows = session.exec(
        select(MemoryItem)
        .where(
            MemoryItem.confirmation_status == "CONFIRMED",
            col(MemoryItem.revoked_at).is_(None),
        )
        .order_by(col(MemoryItem.owner_id), col(MemoryItem.created_at).desc())
    ).all()
    kept: dict[tuple[UUID, str, UUID | None], list[str]] = {}
    count = 0
    for row in rows:
        text = text_of(row.content)
        # only free-text facts; a structured value has its own conflict rule
        if not text or set(row.content) - {"text", "summary"}:
            continue
        seen = kept.setdefault((row.owner_id, row.memory_type, row.subject_id), [])
        if any(same(text, other) for other in seen):
            row.confirmation_status = "SUPERSEDED"
            row.revoked_at = utc_now()
            row.version += 1
            session.add(row)
            count += 1
        else:
            seen.append(text)
    session.commit()
    return count
