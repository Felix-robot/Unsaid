"""The Tiro page: one call draws it, the rest are the moves. See app.bump.sky."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agent.quota import check_daily_quota
from app.api.deps import CurrentUser, SessionDep
from app.bump import service as bumps
from app.bump import sky, theirs
from app.content.service import visible_public_profiles
from app.persona.service import person_page

router = APIRouter(prefix="/sky", tags=["sky"])


class Go(BaseModel):
    drop: list[int] = Field(default_factory=list, max_length=12)
    open: str = Field(
        default="", max_length=400
    )  # the words, as changed by their owner
    give: bool = False  # also offer what Tiro suggested in return


class Turn(BaseModel):
    who: Literal["me", "tiro"]
    text: str = Field(min_length=1, max_length=400)


class Talk(BaseModel):
    turns: list[Turn] = Field(min_length=1, max_length=20)


def _http(exc: bumps.BumpError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.get("")
def read(session: SessionDep, current_user: CurrentUser) -> dict[str, Any]:
    return sky.state(session, current_user.id)


def _shows(
    session: SessionDep, viewer: uuid.UUID, peer: uuid.UUID
) -> dict[str, Any]:
    """Their name card, as this visitor may see it (app/persona/service.py)."""

    card = person_page(session, viewer_id=viewer, target_id=peer)
    page = visible_public_profiles(session, viewer, [peer]).get(peer)
    board = card["cards"].doing if card["cards"] else None
    doing = [board.summary, board.project, board.role] if board else []
    return {
        "headline": card["headline"] or "",
        "bio": page.bio if page else "",
        "doing": "，".join(x for x in doing if x),
        "tags": card["tags"][:8],
    }


@router.get("/people/{person_id}")
def shows(
    person_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    """The basket on their planet: what they chose to show."""

    try:
        name = theirs.person(session, current_user.id, person_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return {"name": name, **_shows(session, current_user.id, person_id)}


@router.post("/people/{person_id}/tiro")
def their_tiro(
    person_id: uuid.UUID, payload: Talk, session: SessionDep, current_user: CurrentUser
) -> dict[str, str]:
    if payload.turns[-1].who != "me":
        raise HTTPException(status_code=422, detail={"code": "TURN", "message": "还没说话"})
    check_daily_quota(session, current_user.id, new_run=False)
    try:
        name = theirs.person(session, current_user.id, person_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return {
        "say": theirs.talk(
            session, user_id=current_user.id, name=name,
            card=_shows(session, current_user.id, person_id),
            turns=[(t.who, t.text) for t in payload.turns],
        )
    }  # fmt: skip


@router.post("/{message_id}:go")
def go(
    message_id: uuid.UUID,
    session: SessionDep,
    current_user: CurrentUser,
    payload: Go | None = None,
) -> dict[str, Any]:
    try:
        bump = sky.go(
            session, user_id=current_user.id, message_id=message_id,
            drop=payload.drop if payload else [],
            words=payload.open if payload else "", give=bool(payload and payload.give),
        )  # fmt: skip
    except bumps.BumpError as exc:
        raise _http(exc)
    return bumps.view(session, bump, current_user.id)


@router.post("/{message_id}:plan")
def plan(
    message_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, Any]:
    """「要不要我去问问 TA？」 tapped: the id of the draft it became."""

    try:
        made = sky.draft_offer(session, user_id=current_user.id, message_id=message_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return {"id": str(made.id)}


@router.post("/{message_id}:hold")
def hold(
    message_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    try:
        sky.hold(session, user_id=current_user.id, message_id=message_id)
    except bumps.BumpError as exc:
        raise _http(exc)
    return {"ok": True}


@router.post("/lamps/{message_id}/{index}:out")
def out(
    message_id: uuid.UUID, index: int, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    try:
        sky.blow_out(
            session, user_id=current_user.id, message_id=message_id, index=index
        )
    except bumps.BumpError as exc:
        raise _http(exc)
    return {"ok": True}
