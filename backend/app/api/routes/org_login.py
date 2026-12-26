"""「用组织账号登录」 and binding an organization account to a Tiros account (app/core/org_login.py)."""

import hashlib
import logging
import secrets
import uuid
from datetime import datetime
from typing import NoReturn

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func
from sqlmodel import Field, SQLModel, select

from app.access_log import log_access
from app.api.deps import CurrentUser, SessionDep, issue_access_token
from app.core import security
from app.core.config import settings
from app.core.org_login import (
    OrgLoginError,
    OrgPerson,
    OrgProvider,
    authorize_url,
    fetch_claims,
    make_ticket,
    person,
    provider,
    providers,
    read_ticket,
)
from app.core.ratelimit import client_ip, ensure_below, rate_limit, record
from app.models import User, UserIdentity, get_datetime_utc

logger = logging.getLogger(__name__)
router = APIRouter(tags=["login"])


class OrgAuthorize(SQLModel):
    url: str


class OrgLoginBody(SQLModel):
    """the code from the organization's redirect, or (consent step) the ticket from the first answer"""

    code: str | None = Field(default=None, min_length=1, max_length=2048)
    ticket: str | None = Field(default=None, min_length=20, max_length=16384)
    terms_version: str | None = Field(default=None, max_length=32)
    cross_border_consent: bool | None = None


class OrgLoginResult(SQLModel):
    access_token: str | None = None
    token_type: str = "bearer"
    needs_consent: bool = False
    # send it back with the consents (the code can't be used twice)
    ticket: str | None = None
    created: bool = False
    email: str | None = None
    name: str | None = None
    org_name: str


class OrgLinkBody(SQLModel):
    code: str = Field(min_length=1, max_length=2048)


class OrgLinkPublic(SQLModel):
    key: str
    name: str
    linked: bool
    member: bool
    linked_at: datetime | None = None


def _fail(code: str, message: str, status: int = 400) -> NoReturn:
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def _provider(key: str) -> OrgProvider:
    p = provider(key)
    if p is None:
        _fail("ORG_LOGIN_OFF", "暂未开通这个组织的登录", 404)
    return p


def _who(p: OrgProvider, body_code: str | None, ticket: str | None) -> OrgPerson:
    try:
        claims = read_ticket(p, ticket) if ticket else fetch_claims(p, body_code or "")
        return person(p, claims)
    except OrgLoginError as exc:
        logger.info("org sign-in %s failed: %s", p.key, exc)
        _fail("ORG_LOGIN_FAILED", f"{p.name} 登录没有成功，请再试一次")


def _placeholder_email(p: OrgProvider, subject: str) -> str:
    digest = hashlib.sha256(f"{p.key}:{subject}".encode()).hexdigest()[:16]
    return f"{p.key}.{digest}@users.tiros.example.com"


def _remember(identity: UserIdentity, who: OrgPerson) -> None:
    identity.email = who.email
    identity.claims = who.claims
    identity.member = who.member
    identity.last_login_at = get_datetime_utc()


@router.get("/login/org/{key}/authorize", response_model=OrgAuthorize)
def org_authorize(
    key: str, state: str = Query(min_length=16, max_length=128)
) -> OrgAuthorize:
    """where to send the browser; the page keeps ``state`` and checks it when the person comes back"""
    return OrgAuthorize(url=authorize_url(_provider(key), state))


@router.post("/login/org/{key}", response_model=OrgLoginResult)
def login_org(
    key: str, request: Request, session: SessionDep, body: OrgLoginBody
) -> OrgLoginResult:
    """Sign in (or sign up) with an organization account. The account is found by the organization's
    subject, else by email when the organization is trusted to have verified it. With no account the answer
    is ``needs_consent`` plus a ticket; the page asks for the sign-up consents and sends the ticket back."""
    p = _provider(key)
    if not body.code and not body.ticket:
        _fail("ORG_LOGIN_FAILED", "缺少登录凭据", 422)
    ip = client_ip(request)
    ensure_below("login:ip", ip, settings.RATE_LIMIT_LOGIN_PER_IP)
    try:
        who = _who(p, body.code, body.ticket)
    except HTTPException:
        record("login:ip", ip, settings.RATE_LIMIT_LOGIN_PER_IP)
        raise
    identity = session.exec(
        select(UserIdentity).where(
            UserIdentity.provider == p.key, UserIdentity.subject == who.subject
        )
    ).first()
    user = session.get(User, identity.user_id) if identity else None
    if user is None and who.email_trusted:
        user = session.exec(
            select(User).where(func.lower(User.email) == who.email)
        ).first()
    created = False
    if user is None:
        terms = (body.terms_version or "").strip()
        if not terms or body.cross_border_consent is not True:
            return OrgLoginResult(
                needs_consent=True,
                ticket=make_ticket(p, who.claims),
                email=who.email,
                name=who.name,
                org_name=p.name,
            )
        rate_limit("signup:ip", ip, settings.RATE_LIMIT_SIGNUP_PER_IP)
        email = who.email
        if (
            not email
            or session.exec(
                select(User.id).where(func.lower(User.email) == email)
            ).first()
        ):
            # their email is someone else's Tiros account (unverified): don't take it over
            email = _placeholder_email(p, who.subject)
        now = get_datetime_utc()
        user = User(
            email=email,
            full_name=who.name or "Tiros 用户",
            # No password: 「忘记密码」 can set one later (with a real email).
            hashed_password=security.get_password_hash(secrets.token_urlsafe(32)),
            terms_version=terms,
            terms_accepted_at=now,
            cross_border_consent_at=now,
        )
        session.add(user)
        session.flush()
        created = True
    if not user.is_active:
        _fail("ACCOUNT_INACTIVE", "这个账号已停用")
    if identity is None:
        identity = UserIdentity(user_id=user.id, provider=p.key, subject=who.subject)
    _remember(identity, who)
    session.add(identity)
    session.commit()
    session.refresh(user)
    log_access(session, request, "REGISTER" if created else "LOGIN", user.id)
    return OrgLoginResult(
        access_token=issue_access_token(user),
        created=created,
        email=user.email,
        name=user.full_name,
        org_name=p.name,
    )


def _links(session: SessionDep, user_id: uuid.UUID) -> list[OrgLinkPublic]:
    mine = {
        i.provider: i
        for i in session.exec(
            select(UserIdentity).where(UserIdentity.user_id == user_id)
        ).all()
    }
    out = []
    for p in providers().values():
        i = mine.get(p.key)
        out.append(
            OrgLinkPublic(
                key=p.key,
                name=p.name,
                linked=i is not None,
                member=bool(i and i.member),
                linked_at=i.created_at if i else None,
            )
        )
    return out


@router.get("/users/me/orgs", response_model=list[OrgLinkPublic])
def my_orgs(session: SessionDep, current_user: CurrentUser) -> list[OrgLinkPublic]:
    return _links(session, current_user.id)


@router.post("/users/me/orgs/{key}", response_model=list[OrgLinkPublic])
def link_org(
    key: str, session: SessionDep, current_user: CurrentUser, body: OrgLinkBody
) -> list[OrgLinkPublic]:
    """bind the organization account the person just signed in to (the code) to this Tiros account"""
    p = _provider(key)
    who = _who(p, body.code, None)
    taken = session.exec(
        select(UserIdentity).where(
            UserIdentity.provider == p.key, UserIdentity.subject == who.subject
        )
    ).first()
    if taken and taken.user_id != current_user.id:
        _fail(
            "ORG_ALREADY_LINKED", f"这个 {p.name} 账号已经绑定了另一个 Tiros 账号", 409
        )
    identity = (
        taken
        or session.exec(
            select(UserIdentity).where(
                UserIdentity.provider == p.key, UserIdentity.user_id == current_user.id
            )
        ).first()
    )
    if identity is None:
        identity = UserIdentity(
            user_id=current_user.id, provider=p.key, subject=who.subject
        )
    identity.subject = who.subject
    _remember(identity, who)
    session.add(identity)
    session.commit()
    return _links(session, current_user.id)


@router.delete("/users/me/orgs/{key}", response_model=list[OrgLinkPublic])
def unlink_org(
    key: str, session: SessionDep, current_user: CurrentUser
) -> list[OrgLinkPublic]:
    p = _provider(key)
    identity = session.exec(
        select(UserIdentity).where(
            UserIdentity.provider == p.key, UserIdentity.user_id == current_user.id
        )
    ).first()
    if identity is not None:
        if current_user.email.endswith("@users.tiros.example.com"):
            _fail(
                "ORG_ONLY_SIGN_IN",
                f"这个账号只能用 {p.name} 登录，先绑定邮箱再解绑",
                409,
            )
        session.delete(identity)
        session.commit()
    return _links(session, current_user.id)


def member_orgs(session: SessionDep, user_id: uuid.UUID) -> list[str]:
    """names of the organizations that say this person is a member (for the profile)"""
    known = providers()
    if not known:
        return []
    rows = session.exec(
        select(UserIdentity.provider).where(
            UserIdentity.user_id == user_id,
            UserIdentity.member == True,  # noqa: E712
        )
    ).all()
    return [known[k].name for k in rows if k in known]
