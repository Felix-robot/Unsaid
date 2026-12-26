"""Tiro's follow-up questions after the first card (画像追问).

The first card comes from a few open questions (AiCardStarter). Everything after
that is asked as taps: Tiro posts one message in the user's Tiro chat with
single/multiple-choice questions and short fill-ins, only for the fields the
profile still lacks. Answers are the user's own input, so they are saved at
once (no proposal step) and synced to the public page so matching uses them.

A question is asked once: when a quiz is answered its ids are remembered in the
message, and a later quiz skips them even if the user left a fill-in blank.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from app.agent.models import AgentMessage, AgentSession, Profile, utc_now
from app.content.profiles import PublicProfile
from app.persona.service import (
    apply_profile_proposal,
    cards_of,
    sync_public_profile_from_persona,
)

QUIZ_TYPE = "profile_quiz"
MAX_QUESTIONS = 6
OTHER_MAX = 20
FILL_MAX = 60
INTRO = "名片生成好了。再点几下，帮我把你了解得更准，找人时能更快对上："


@dataclass(frozen=True)
class Question:
    id: str
    kind: str  # one | many | fill
    title: str
    options: tuple[str, ...] = ()
    other: bool = False  # a short 「其他」 fill-in next to the options
    required: bool = True
    placeholder: str = ""
    skip: tuple[str, ...] = field(default=())  # options that write nothing

    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "options": list(self.options),
            "other": self.other,
            "required": self.required,
        }
        if self.placeholder:
            out["placeholder"] = self.placeholder
        return out


QUESTIONS: tuple[Question, ...] = (
    # round 1: what a community's talent registry needs first (HUSTAB 人才库登记, 12-14)
    Question(
        "school",
        "fill",
        "学校、专业和年级？（工作了就写单位和岗位）",
        placeholder="例：在读，学设计；或 工作两年，做产品",
    ),
    Question(
        "status",
        "one",
        "你现在处在哪一步？",
        ("探索方向", "寻找想法", "组建团队", "已有项目"),
    ),
    Question(
        "help",
        "many",
        "最近最想要哪种帮助？（可多选）",
        ("找合伙人", "招募成员", "找用户", "求建议", "求资源"),
    ),
    Question(
        "skills",
        "many",
        "你擅长哪些方向？（可多选）",
        (
            "AI/大模型",
            "算法",
            "前端",
            "后端",
            "硬件/机器人",
            "产品",
            "设计",
            "运营增长",
            "商业/融资",
            "内容/新媒体",
        ),
        other=True,
    ),
    Question(
        "interest",
        "many",
        "对哪些领域感兴趣？（可多选）",
        (
            "AI 应用",
            "机器人",
            "教育",
            "医疗健康",
            "游戏娱乐",
            "社交社区",
            "金融商业",
            "内容创作",
            "开源工具",
            "公益",
        ),
        other=True,
    ),
    Question(
        "location",
        "one",
        "你平时在哪个城市？",
        ("武汉", "北京", "上海", "深圳", "杭州", "广州"),
        other=True,
    ),
    # round 2 (a day later)
    Question(
        "progress",
        "one",
        "手上的项目做到哪了？",
        ("还没有项目", "想法", "验证中", "开发中", "已上线"),
        skip=("还没有项目",),
    ),
    Question(
        "project",
        "fill",
        "正在做的项目叫什么？（没有可不填）",
        required=False,
        placeholder="例：帮人记事的小程序",
    ),
    Question(
        "role",
        "one",
        "在团队里你一般负责？",
        ("技术", "产品", "设计", "运营", "商业", "还没定"),
        other=True,
        skip=("还没定",),
    ),
    Question(
        "offer",
        "many",
        "你能给别人提供什么？（可多选）",
        (
            "技术开发",
            "设计",
            "产品建议",
            "比赛/项目经验",
            "算力/设备",
            "场地",
            "导师/行业人脉",
            "用户/渠道",
        ),
        other=True,
    ),
    Question(
        "past",
        "fill",
        "做过的项目或比赛？（选填，一句话）",
        required=False,
        placeholder="例：2026 挑战杯省一，做过 AI 记账 App",
    ),
)
BY_ID = {q.id: q for q in QUESTIONS}


def _missing(profile: Profile, institution: str) -> list[Question]:
    cards = cards_of(profile)
    offer = cards.can_offer
    empty = {
        "school": not institution.strip(),
        "status": not cards.doing.status,
        "help": not cards.help_wanted.options,
        "skills": not profile.skills,
        "interest": True,  # tags can't tell interests apart: asked once, like every question
        "location": not (profile.location or "").strip(),
        "progress": not cards.doing.progress,
        "project": not cards.doing.project,
        "role": not cards.doing.role,
        "offer": not offer.summary,
        "past": not (offer.projects or offer.competitions),
    }
    return [q for q in QUESTIONS if empty[q.id]]


def _page(session: Session, owner_id: uuid.UUID) -> PublicProfile | None:
    return session.exec(
        select(PublicProfile).where(PublicProfile.user_id == owner_id)
    ).first()


def _quizzes(session: Session, owner_id: uuid.UUID) -> list[AgentMessage]:
    rows = session.exec(
        select(AgentMessage)
        .join(AgentSession, col(AgentSession.id) == col(AgentMessage.session_id))
        .where(
            AgentSession.owner_id == owner_id,
            AgentMessage.role == "assistant",
            col(AgentMessage.run_id).is_(None),
        )
        .order_by(col(AgentMessage.created_at).desc())
        .limit(50)
    ).all()
    return [m for m in rows if (m.content_json or {}).get("type") == QUIZ_TYPE]


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _profile(session: Session, owner_id: uuid.UUID) -> Profile | None:
    return session.exec(select(Profile).where(Profile.owner_id == owner_id)).first()


def _has_card(profile: Profile | None) -> bool:
    return bool(
        profile and ((profile.headline or "").strip() or (profile.bio or "").strip())
    )


def post_quiz(
    session: Session, *, owner_id: uuid.UUID, session_id: uuid.UUID | None
) -> AgentMessage | None:
    """Post the follow-up questions into the user's Tiro chat, once.

    Nothing is posted when the first card isn't there yet, when an unanswered
    quiz is still in the chat, or when every question was asked already.
    """

    profile = _profile(session, owner_id)
    page = _page(session, owner_id)
    # older accounts wrote their intro on the page only: that counts as a card too
    page_card = bool(
        page and ((page.headline or "").strip() or (page.bio or "").strip())
    )
    if not (_has_card(profile) or page_card):
        return None
    if profile is None:  # read-only stand-in: everything counts as missing
        profile = Profile(owner_id=owner_id)
    previous = _quizzes(session, owner_id)
    if any(not (m.content_json or {}).get("answered") for m in previous):
        return None
    # the next round waits a day: answering one card must not pop up another
    if previous and _aware(previous[0].created_at) > utc_now() - timedelta(days=1):
        return None
    # nor in the middle of something with another person (app.bump)
    chat = select(AgentMessage).join(
        AgentSession, col(AgentSession.id) == col(AgentMessage.session_id)
    )
    latest = session.exec(
        chat.where(AgentSession.owner_id == owner_id)
        .order_by(col(AgentMessage.created_at).desc())
        .limit(4)
    ).all()
    if any(
        str((m.content_json or {}).get("type")).startswith(("bump", "people_search"))
        for m in latest
    ):
        return None
    asked = {qid for m in previous for qid in (m.content_json or {}).get("asked", [])}
    todo = [
        q
        for q in _missing(profile, page.institution if page else "")
        if q.id not in asked
    ][:MAX_QUESTIONS]
    if not todo or not any(q.required for q in todo):
        return None
    agent_session = None
    if session_id is not None:
        agent_session = session.get(AgentSession, session_id)
        if agent_session and (
            agent_session.owner_id != owner_id or agent_session.status != "ACTIVE"
        ):
            agent_session = None
    if agent_session is None:
        agent_session = session.exec(
            select(AgentSession)
            .where(AgentSession.owner_id == owner_id, AgentSession.status == "ACTIVE")
            .order_by(col(AgentSession.last_active_at).desc())
        ).first()
    if agent_session is None:
        agent_session = AgentSession(owner_id=owner_id)
        session.add(agent_session)
        session.flush()
    session.flush()
    session.refresh(agent_session, with_for_update=True)
    agent_session.last_message_seq += 1
    agent_session.last_active_at = utc_now()
    message = AgentMessage(
        session_id=agent_session.id,
        run_id=None,
        seq=agent_session.last_message_seq,
        role="assistant",
        content=INTRO,
        content_json={
            "type": QUIZ_TYPE,
            "questions": [q.public() for q in todo],
            "asked": [q.id for q in todo],
            "answered": False,
        },
    )
    session.add(agent_session)
    session.add(message)
    session.flush()
    return message


class QuizAnswerError(ValueError):
    pass


def _clean(text: object, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _picks(q: Question, raw: dict[str, Any]) -> tuple[list[str], str]:
    picks = [str(p) for p in raw.get("pick") or [] if str(p) in q.options]
    picks = list(dict.fromkeys(picks))
    text = _clean(raw.get("text"), FILL_MAX if q.kind == "fill" else OTHER_MAX)
    if q.kind != "fill" and not q.other:
        text = ""
    if q.kind == "one" and len(picks) > 1:
        picks = picks[:1]
    if q.kind == "one" and picks and text:
        text = ""  # one choice: a picked option wins over the 其他 box
    return picks, text


def answer_quiz(
    session: Session,
    *,
    owner_id: uuid.UUID,
    message_id: uuid.UUID,
    answers: dict[str, Any],
) -> AgentMessage:
    message = session.get(AgentMessage, message_id)
    agent_session = session.get(AgentSession, message.session_id) if message else None
    cj = dict(message.content_json or {}) if message else {}
    if (
        message is None
        or agent_session is None
        or agent_session.owner_id != owner_id
        or cj.get("type") != QUIZ_TYPE
    ):
        raise LookupError("quiz not found")
    if cj.get("answered"):
        raise QuizAnswerError("这几道题已经回答过了")

    asked = [BY_ID[i] for i in cj.get("asked", []) if i in BY_ID]
    got: dict[str, tuple[list[str], str]] = {}
    for q in asked:
        raw = answers.get(q.id)
        picks, text = _picks(q, raw if isinstance(raw, dict) else {})
        if q.required and not picks and not text:
            raise QuizAnswerError(f"还有一题没选：{q.title}")
        got[q.id] = (picks, text)

    profile = _profile(session, owner_id) or Profile(owner_id=owner_id)
    patch: dict[str, Any] = {}
    doing: dict[str, Any] = {}
    shown: list[str] = []

    def value(qid: str) -> tuple[list[str], str]:
        return got.get(qid, ([], ""))

    picks, text = value("status")
    if picks:
        doing["status"] = picks[0]
    picks, _ = value("progress")
    if picks and picks[0] not in BY_ID["progress"].skip:
        doing["progress"] = picks[0]
    picks, text = value("role")
    role = text or (picks[0] if picks and picks[0] not in BY_ID["role"].skip else "")
    if role:
        doing["role"] = role
    _, text = value("project")
    if text:
        doing["project"] = text[:30]
    cards: dict[str, Any] = {}
    if doing:
        cards["doing"] = doing
    picks, _ = value("help")
    if picks:
        cards["help_wanted"] = {"options": picks}
    picks, text = value("offer")
    offer = picks + ([text] if text else [])
    can_offer: dict[str, Any] = {}
    if offer:
        can_offer["summary"] = "可以提供：" + "、".join(offer)
    _, text = value("past")
    if text:
        done = [i.model_dump(mode="json") for i in cards_of(profile).can_offer.projects]
        can_offer["projects"] = (done + [{"text": text}])[-5:]
    if can_offer:
        cards["can_offer"] = can_offer
    if cards:
        patch["cards"] = cards
    picks, text = value("skills")
    skills = picks + ([text] if text else [])
    if skills:
        known = list(profile.skills or [])
        folded = {s.casefold() for s in known}
        patch["skills"] = (known + [s for s in skills if s.casefold() not in folded])[
            :20
        ]
        patch["tags"] = skills
    picks, text = value("interest")
    interests = picks + ([text] if text else [])
    if interests:
        patch["tags"] = [*patch.get("tags", []), *interests]
    picks, text = value("location")
    loc = text or (picks[0] if picks else "")
    if loc:
        patch["location"] = loc

    for q in asked:
        picks, text = got[q.id]
        said = "、".join(picks + ([text] if text else []))
        if said:
            shown.append(f"{q.title.split('？')[0]}：{said}")

    if patch:
        try:
            apply_profile_proposal(profile, patch)
        except ValueError as exc:  # pydantic ValidationError is a ValueError
            raise QuizAnswerError("有一项填得太长了，改短一点再试") from exc
        profile.version += 1
        profile.updated_at = utc_now()
        session.add(profile)
        session.flush()
        sync_public_profile_from_persona(session, owner_id, profile, patch)
    _, school = value("school")
    if school:
        page = session.exec(
            select(PublicProfile).where(PublicProfile.user_id == owner_id)
        ).first()
        if page is None:
            sync_public_profile_from_persona(session, owner_id, profile, {})
            page = session.exec(
                select(PublicProfile).where(PublicProfile.user_id == owner_id)
            ).first()
        if page is not None:
            page.institution = school[:120]
            page.version += 1
            page.updated_at = utc_now()
            session.add(page)

    message.content_json = {
        **cj,
        "answered": True,
        "answers": {k: {"pick": v[0], "text": v[1]} for k, v in got.items()},
        "summary": shown,
    }
    session.add(message)
    session.commit()
    session.refresh(message)
    return message
