"""Tiro to Tiro (碰一下): confirm a draft, answer, nod. See app.bump.service."""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agent.quota import check_daily_quota
from app.api.deps import CurrentUser, SessionDep
from app.bump import daily
from app.bump import service as bumps
from app.compliance import moderation
from app.core.ratelimit import rate_limit

router = APIRouter(prefix="/bumps", tags=["bumps"])


class DraftSend(BaseModel):
    drop: list[int] = Field(default_factory=list, max_length=30)
    carry: list[int] = Field(default_factory=list, max_length=30)
    blind: bool = False  # ask about the matter first, without my name


class DraftStart(BaseModel):
    user_id: uuid.UUID
    text: str = Field(min_length=1, max_length=500)
    session_id: uuid.UUID | None = None


class Again(BaseModel):
    want: bool


class Accept(BaseModel):
    plan: str = Field(default="", max_length=200)


class Decline(BaseModel):
    stop: bool = False
    word: str = Field(default="", max_length=60)


def _http(exc: bumps.BumpError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.get("/active")
def active(session: SessionDep, current_user: CurrentUser) -> dict[str, Any]:
    return bumps.active(session, current_user.id)


@router.post("/drafts")
def start(
    payload: DraftStart, session: SessionDep, current_user: CurrentUser
) -> dict[str, str]:
    rate_limit("bump-draft:user", str(current_user.id), "40/3600")
    check_daily_quota(session, current_user.id, new_run=False)
    try:
        message = bumps.start_draft(
            session, user_id=current_user.id, peer_id=payload.user_id,
            text=payload.text, session_id=payload.session_id,
        )  # fmt: skip
    except bumps.BumpError as exc:
        raise _http(exc)
    return {"message_id": str(message.id), "session_id": str(message.session_id)}


@router.post("/drafts/{message_id}:send")
def send(
    message_id: uuid.UUID, payload: DraftSend, session: SessionDep, current_user: CurrentUser,
) -> dict[str, Any]:  # fmt: skip
    try:
        bump = bumps.send_draft(
            session, user_id=current_user.id, message_id=message_id,
            drop=payload.drop, carry=payload.carry, blind=payload.blind,
        )  # fmt: skip
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)


@router.post("/drafts/{message_id}:cancel")
def cancel(
    message_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    try:
        bumps.cancel_draft(session, user_id=current_user.id, message_id=message_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return {"ok": True}


class DailyAnswer(BaseModel):
    text: str = Field(default="", max_length=40)
    share: bool = False


@router.post("/daily/{message_id}")
def answer_daily(
    message_id: uuid.UUID,
    payload: DailyAnswer,
    session: SessionDep,
    current_user: CurrentUser,
) -> dict[str, Any]:
    """The small question every few days (app.bump.daily)."""

    if payload.share and payload.text:
        moderation.check_texts(
            None, [payload.text], kind="profile", user_id=current_user.id
        )
    try:
        return daily.answer(
            session,
            owner_id=current_user.id,
            message_id=message_id,
            text=payload.text,
            share=payload.share,
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="没有找到这个问题")


@router.get("/{bump_id}")
def read(
    bump_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    try:
        return bumps.get_view(session, current_user.id, bump_id)
    except bumps.BumpError as exc:
        raise _http(exc)


@router.post("/{bump_id}:accept")
def accept(
    bump_id: uuid.UUID,
    session: SessionDep,
    current_user: CurrentUser,
    payload: Accept | None = None,
) -> dict[str, Any]:
    try:
        bump = bumps.accept(
            session, user_id=current_user.id, bump_id=bump_id,
            plan=payload.plan if payload else "",
        )  # fmt: skip
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)


@router.post("/{bump_id}:decline")
def decline(
    bump_id: uuid.UUID, payload: Decline, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    try:
        bump = bumps.decline(
            session, user_id=current_user.id, bump_id=bump_id,
            stop=payload.stop, word=payload.word,
        )  # fmt: skip
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)


@router.post("/{bump_id}:take")
def take(
    bump_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    """The time the other side named works for me."""

    try:
        bump = bumps.take_offer(session, user_id=current_user.id, bump_id=bump_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)


@router.post("/{bump_id}:nod")
def nod(
    bump_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    try:
        bump = bumps.nod(session, user_id=current_user.id, bump_id=bump_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)


@router.post("/{bump_id}:again")
def again(
    bump_id: uuid.UUID, payload: Again, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    try:
        bump = bumps.again(
            session, user_id=current_user.id, bump_id=bump_id, want=payload.want
        )
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)
