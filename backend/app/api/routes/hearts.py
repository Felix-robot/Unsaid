"""碰心意 and answering 偶尔问问. See app.bump.heart."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep
from app.api.routes.bumps import _http
from app.bump import heart
from app.bump.service import BumpError
from app.core.ratelimit import rate_limit

router = APIRouter(prefix="/hearts", tags=["hearts"])


class Wish(BaseModel):
    to: uuid.UUID
    kind: str


class Answer(BaseModel):
    action: Literal["want", "later", "no", "never"]


class Consent(BaseModel):
    yes: bool


@router.get("")
def overview(session: SessionDep, current_user: CurrentUser) -> dict[str, Any]:
    return heart.overview(session, current_user.id)


@router.post("")
def wish(
    payload: Wish, session: SessionDep, current_user: CurrentUser
) -> dict[str, str]:
    rate_limit("heart:user", str(current_user.id), "40/3600")
    try:
        return heart.wish(
            session, user_id=current_user.id, to=payload.to, kind=payload.kind
        )
    except BumpError as exc:
        raise _http(exc)


@router.post("/consent")
def consent(
    payload: Consent, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    rate_limit("heart:user", str(current_user.id), "40/3600")
    try:
        return heart.consent(session, user_id=current_user.id, yes=payload.yes)
    except BumpError as exc:
        raise _http(exc)


@router.post("/{wish_id}:withdraw")
def withdraw(
    wish_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    try:
        heart.withdraw(session, user_id=current_user.id, wish_id=wish_id)
    except BumpError as exc:
        raise _http(exc)
    return {"ok": True}


@router.post("/asks/{ask_id}:answer")
def answer(
    ask_id: uuid.UUID, payload: Answer, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    rate_limit("heart:user", str(current_user.id), "40/3600")
    try:
        return heart.answer(
            session, user_id=current_user.id, ask_id=ask_id, action=payload.action
        )
    except BumpError as exc:
        raise _http(exc)
