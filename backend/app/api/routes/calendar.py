"""日历 (app.bump.calendar): one's own, never shown to anybody else."""

import datetime as dt
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlmodel import select

from app.api.deps import CurrentUser, SessionDep
from app.bump import calendar
from app.bump.models import CalendarItem
from app.bump.service import now_cn

router = APIRouter(prefix="/calendar", tags=["calendar"])


class NewItem(BaseModel):
    title: str = Field(min_length=1, max_length=40)
    date: dt.date
    s: int | None = Field(default=None, ge=0, lt=24 * 60)

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("title must not be blank")
        return value


@router.get("")
def read(session: SessionDep, current_user: CurrentUser) -> list[dict[str, Any]]:
    return calendar.listing(session, current_user.id, now_cn().date())


@router.post("")
def create(
    payload: NewItem, session: SessionDep, current_user: CurrentUser
) -> dict[str, str]:
    count = session.exec(
        select(func.count())
        .select_from(CalendarItem)
        .where(CalendarItem.owner_id == current_user.id)
    ).one()
    if count >= calendar.MAX_ITEMS:
        raise HTTPException(status_code=409, detail="日历记满了，先删几条旧的")
    item = calendar.add(
        session, current_user.id, payload.title, payload.date.isoformat(), payload.s
    )
    session.commit()
    return {"id": str(item.id)}


@router.delete("/{item_id}")
def remove(
    item_id: uuid.UUID, session: SessionDep, current_user: CurrentUser
) -> dict[str, bool]:
    item = session.get(CalendarItem, item_id)
    if item is None or item.owner_id != current_user.id:
        raise HTTPException(status_code=404, detail="这条已经不在了")
    session.delete(item)
    session.commit()
    return {"ok": True}
