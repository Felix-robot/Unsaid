"""The big screen at an event (/stage/<group code>). Works only while the
group's code is listed in STAGE_CODES (comma separated); people join the group
the usual way, by scanning its code. The host switches it between 摆摊 and 路演."""

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session, select

from app.api.deps import CurrentUser, SessionDep
from app.bump import heart
from app.community.invite_codes import normalize_code
from app.community.models import Community, CommunityInvite
from app.community.policy import can_manage_community
from app.core.ratelimit import client_ip, rate_limit

router = APIRouter(prefix="/venue", tags=["venue"])


class Phase(BaseModel):
    phase: Literal["booth", "show", "after"]


def _room(session: Session, raw: str) -> tuple[str, Community]:
    code = normalize_code(raw)
    if code and code in heart.open_codes():
        invite = session.exec(
            select(CommunityInvite).where(CommunityInvite.code == code)
        ).first()
        group = session.get(Community, invite.community_id) if invite else None
        if group and group.status == "ACTIVE":
            return code, group
    raise HTTPException(
        status_code=404,
        detail={"code": "STAGE_CLOSED", "message": "这个群没有打开大屏"},
    )


def _hosted(session: Session, raw: str, user: CurrentUser) -> Community:
    _, group = _room(session, raw)
    if not can_manage_community(session, group, user.id):
        raise HTTPException(
            status_code=403,
            detail={"code": "NOT_HOST", "message": "只有主持人能切换大屏"},
        )
    return group


@router.get("/{code}/stage")
def screen(code: str, request: Request, session: SessionDep) -> dict[str, Any]:
    rate_limit("venue-stage:ip", client_ip(request), "600/60")
    code, group = _room(session, code)
    return {"code": code, "name": group.name, **heart.screen(session, group)}


@router.get("/{code}/host")
def host(code: str, session: SessionDep, current_user: CurrentUser) -> dict[str, bool]:
    _, group = _room(session, code)
    return {"host": can_manage_community(session, group, current_user.id)}


@router.post("/{code}/phase")
def set_phase(
    code: str, payload: Phase, session: SessionDep, current_user: CurrentUser
) -> dict[str, str]:
    heart.set_phase(session, _hosted(session, code, current_user), payload.phase)
    return {"phase": payload.phase}


@router.post("/{code}/ask")
def ask(code: str, session: SessionDep, current_user: CurrentUser) -> dict[str, int]:
    """A round of 偶尔问问 now, for the talk on stage. The number asked says
    nothing about anyone's wish: it never depends on one."""

    group = _hosted(session, code, current_user)
    return {"asked": heart.ask_round(session, group, by_host=True)}


@router.post("/{code}/release")
def release(
    code: str, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    """Close the round now, for everyone at once."""

    group = _hosted(session, code, current_user)
    return {"released": heart.release(session, group, by_host=True)}
