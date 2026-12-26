"""Trust levels on a profile: endorsements (他人认可), work links (有作品) and school mail
verification (学校邮箱认证). Rules are in app.trust.service."""

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import EmailStr
from sqlmodel import Field, SQLModel, col, select

from app.agent.models import utc_now
from app.api.deps import CurrentUser, SessionDep
from app.api.routes.public_profiles import profile_views_for
from app.content.profiles import PublicProfile
from app.content.service import hidden_author_ids
from app.core.config import settings
from app.core.ratelimit import client_ip, rate_limit
from app.email_codes import check_code, issue_code, mail_code
from app.trust import service as trust
from app.trust.models import SchoolVerification, TagEndorsement, TagEvidence

router = APIRouter(tags=["trust"])


def _err(code: int, key: str, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"code": key, "message": message})


class Endorser(SQLModel):
    id: uuid.UUID | None = None  # the endorsement id; only on my own page (to hide one)
    display_name: str
    handle: str | None = None
    note: str = ""
    hidden: bool = False
    at: datetime


class TagTrustView(SQLModel):
    text: str
    level: str  # self | endorsed | work
    endorse_count: int
    work_url: str | None = None
    endorsed_by_me: bool = False
    endorsers: list[Endorser] = []


class ProfileTrustView(SQLModel):
    user_id: uuid.UUID
    school_domain: str | None = None
    can_endorse: bool = False
    endorse_left_today: int = 0
    tags: list[TagTrustView]


def _names(session: SessionDep, ids: set[uuid.UUID]) -> dict[uuid.UUID, PublicProfile]:
    if not ids:
        return {}
    return {
        p.user_id: p
        for p in session.exec(
            select(PublicProfile).where(col(PublicProfile.user_id).in_(ids))
        ).all()
    }


@router.get("/trust/users/{user_id}", response_model=ProfileTrustView)
def get_trust(
    session: SessionDep, current_user: CurrentUser, user_id: uuid.UUID
) -> ProfileTrustView:
    """The trust marks of a profile, for the tags this viewer may see on it."""
    me = user_id == current_user.id
    profile = session.exec(
        select(PublicProfile).where(PublicProfile.user_id == user_id)
    ).first()
    if profile is None or (
        not me
        and (
            profile.visibility != "PUBLIC"
            or user_id in hidden_author_ids(session, current_user.id)
        )
    ):
        raise _err(404, "PUBLIC_PROFILE_NOT_FOUND", "Public profile not found")
    shown = profile_views_for(session, current_user.id, [profile])[0].tags
    marks = trust.tag_trust(session, user_id)
    hidden_rows: dict[str, list[TagEndorsement]] = {}
    if me:
        for row in session.exec(
            select(TagEndorsement).where(
                TagEndorsement.owner_id == user_id,
                col(TagEndorsement.hidden_at).is_not(None),
            )
        ).all():
            hidden_rows.setdefault(row.normalized_tag, []).append(row)
    every = [r for t in marks.values() for r in t.endorsements] + [
        r for rows in hidden_rows.values() for r in rows
    ]
    people = _names(session, {r.endorser_id for r in every})
    tags: list[TagTrustView] = []
    for tag in shown:
        norm = trust.normalize_tag(tag.text)
        mark = marks.get(norm, trust.TagTrust())
        rows = trust.visible_endorsers(session, current_user.id, mark.endorsements)
        endorsers = [
            Endorser(
                id=r.id if me else None,
                display_name=people[r.endorser_id].display_name
                if r.endorser_id in people
                else "Tiros 用户",
                handle=people[r.endorser_id].handle
                if r.endorser_id in people
                and people[r.endorser_id].visibility == "PUBLIC"
                else None,
                note=r.note,
                at=r.created_at,
            )
            for r in rows
        ]
        if me:
            endorsers += [
                Endorser(
                    id=r.id,
                    display_name=people[r.endorser_id].display_name
                    if r.endorser_id in people
                    else "Tiros 用户",
                    note=r.note,
                    hidden=True,
                    at=r.created_at,
                )
                for r in hidden_rows.get(norm, [])
            ]
        tags.append(
            TagTrustView(
                text=tag.text,
                level=mark.level,
                endorse_count=len(rows),
                work_url=mark.work_url,
                endorsed_by_me=any(
                    r.endorser_id == current_user.id for r in mark.endorsements
                ),
                endorsers=endorsers[:20],
            )
        )
    can = not me and trust.tied(session, current_user.id, user_id)
    return ProfileTrustView(
        user_id=user_id,
        school_domain=trust.school_domain(session, user_id),
        can_endorse=can,
        endorse_left_today=max(
            0, trust.ENDORSE_PER_DAY - trust.endorsed_today(session, current_user.id)
        )
        if can
        else 0,
        tags=tags,
    )


class EndorseIn(SQLModel):
    tag: str = Field(min_length=1, max_length=40)
    note: str = Field(default="", max_length=60)


@router.post("/trust/users/{user_id}/endorsements", status_code=status.HTTP_201_CREATED)
def endorse(
    session: SessionDep, current_user: CurrentUser, user_id: uuid.UUID, body: EndorseIn
) -> dict[str, str]:
    """认可 one of someone's tags. Only people with a tie (shared group, contact, mutual
    follow), at most ENDORSE_PER_DAY a day; endorsing the same tag again updates the note."""
    if user_id == current_user.id:
        raise _err(400, "ENDORSE_SELF", "不能认可自己")
    if user_id in hidden_author_ids(session, current_user.id):
        raise _err(404, "PUBLIC_PROFILE_NOT_FOUND", "Public profile not found")
    tag = trust.owner_tag(session, user_id, body.tag)
    if tag is None:
        raise _err(404, "TAG_NOT_FOUND", "对方的主页上没有这个标签")
    if not trust.tied(session, current_user.id, user_id):
        raise _err(
            403,
            "ENDORSE_NOT_TIED",
            "和对方同在一个群、互相关注或加了联系人之后才能认可",
        )
    note = " ".join(body.note.split())
    row = session.exec(
        select(TagEndorsement).where(
            TagEndorsement.owner_id == user_id,
            TagEndorsement.normalized_tag == tag.normalized_tag,
            TagEndorsement.endorser_id == current_user.id,
        )
    ).first()
    if row is None:
        if trust.endorsed_today(session, current_user.id) >= trust.ENDORSE_PER_DAY:
            raise _err(
                429,
                "ENDORSE_DAILY_LIMIT",
                f"今天的认可次数用完了（每天 {trust.ENDORSE_PER_DAY} 次）",
            )
        row = TagEndorsement(
            owner_id=user_id,
            normalized_tag=tag.normalized_tag,
            endorser_id=current_user.id,
            note=note,
        )
    else:
        row.note = note
    session.add(row)
    session.commit()
    return {"status": "ok"}


@router.delete(
    "/trust/users/{user_id}/endorsements", status_code=status.HTTP_204_NO_CONTENT
)
def withdraw(
    session: SessionDep, current_user: CurrentUser, user_id: uuid.UUID, tag: str
) -> None:
    norm = trust.normalize_tag(tag)
    row = session.exec(
        select(TagEndorsement).where(
            TagEndorsement.owner_id == user_id,
            TagEndorsement.normalized_tag == norm,
            TagEndorsement.endorser_id == current_user.id,
        )
    ).first()
    if row is not None:
        session.delete(row)
        session.commit()


class HideIn(SQLModel):
    hidden: bool


@router.put(
    "/trust/me/endorsements/{endorsement_id}", status_code=status.HTTP_204_NO_CONTENT
)
def hide_endorsement(
    session: SessionDep,
    current_user: CurrentUser,
    endorsement_id: uuid.UUID,
    body: HideIn,
) -> None:
    """Hide (or show again) one endorsement on my page. Hidden ones don't count."""
    row = session.get(TagEndorsement, endorsement_id)
    if row is None or row.owner_id != current_user.id:
        raise _err(404, "ENDORSEMENT_NOT_FOUND", "Not found")
    row.hidden_at = utc_now() if body.hidden else None
    session.add(row)
    session.commit()


class WorkIn(SQLModel):
    tag: str = Field(min_length=1, max_length=40)
    url: str = Field(min_length=8, max_length=300)


@router.put("/trust/me/work", status_code=status.HTTP_204_NO_CONTENT)
def set_work(session: SessionDep, current_user: CurrentUser, body: WorkIn) -> None:
    """Attach a link to work (repo, portfolio, live product) to one of my tags: 「有作品」."""
    tag = trust.owner_tag(session, current_user.id, body.tag)
    if tag is None:
        raise _err(404, "TAG_NOT_FOUND", "先把这个标签加到主页上")
    url = body.url.strip()
    if not trust.valid_work_url(url):
        raise _err(422, "WORK_URL_INVALID", "请填 http:// 或 https:// 开头的链接")
    row = session.exec(
        select(TagEvidence).where(
            TagEvidence.user_id == current_user.id,
            TagEvidence.normalized_tag == tag.normalized_tag,
        )
    ).first() or TagEvidence(
        user_id=current_user.id, normalized_tag=tag.normalized_tag, url=url
    )
    row.url = url
    row.created_at = utc_now()
    session.add(row)
    session.commit()


@router.delete("/trust/me/work", status_code=status.HTTP_204_NO_CONTENT)
def clear_work(session: SessionDep, current_user: CurrentUser, tag: str) -> None:
    norm = trust.normalize_tag(tag)
    row = session.exec(
        select(TagEvidence).where(
            TagEvidence.user_id == current_user.id, TagEvidence.normalized_tag == norm
        )
    ).first()
    if row is not None:
        session.delete(row)
        session.commit()


class SchoolCodeIn(SQLModel):
    email: EmailStr = Field(max_length=255)


class SchoolVerifyIn(SQLModel):
    email: EmailStr = Field(max_length=255)
    code: str = Field(min_length=1, max_length=12)


def _emails_enabled() -> bool:
    return settings.emails_enabled


def _school_domain(email: str) -> str:
    domain = email.rsplit("@", 1)[-1].strip().lower()
    if not trust.is_school_domain(domain):
        raise _err(422, "SCHOOL_EMAIL_INVALID", "请用学校邮箱（例如 xxx@hust.edu.cn）")
    return domain


@router.post("/trust/me/school/code")
def school_code(
    request: Request, session: SessionDep, current_user: CurrentUser, body: SchoolCodeIn
) -> dict[str, int]:
    """Mail a 6-digit code to a school mailbox (domain ending in .edu / .edu.xx / .ac.xx)."""
    email = str(body.email)
    _school_domain(email)
    if not _emails_enabled():
        raise _err(400, "EMAILS_DISABLED", "邮件服务还没有开通")
    rate_limit(
        "email-code:ip", client_ip(request), settings.RATE_LIMIT_EMAIL_CODE_PER_IP
    )
    rate_limit(
        "email-code:email",
        email.strip().lower(),
        settings.RATE_LIMIT_EMAIL_CODE_PER_EMAIL,
    )
    rate_limit(
        "school-code:user",
        str(current_user.id),
        settings.RATE_LIMIT_EMAIL_CODE_PER_EMAIL,
    )
    row, code = issue_code(session, email, "school")
    if not mail_code(email, code, "school"):
        session.delete(row)
        session.commit()
        raise _err(502, "EMAIL_SEND_FAILED", "验证码发送失败，请稍后再试")
    return {"resend_after": 60, "expires_in": 1800}


@router.post("/trust/me/school/verify")
def school_verify(
    session: SessionDep, current_user: CurrentUser, body: SchoolVerifyIn
) -> dict[str, str]:
    email = str(body.email)
    domain = _school_domain(email)
    check_code(session, email, "school", body.code)
    row = session.get(SchoolVerification, current_user.id) or SchoolVerification(
        user_id=current_user.id, domain=domain
    )
    row.domain = domain
    row.verified_at = utc_now()
    session.add(row)
    session.commit()
    return {"domain": domain}


@router.delete("/trust/me/school", status_code=status.HTTP_204_NO_CONTENT)
def school_clear(session: SessionDep, current_user: CurrentUser) -> None:
    row = session.get(SchoolVerification, current_user.id)
    if row is not None:
        session.delete(row)
        session.commit()
