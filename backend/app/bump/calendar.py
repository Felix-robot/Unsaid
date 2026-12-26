"""日历: what was settled between two Tiros is in it by itself; one can add
one's own lines by hand or by telling Tiro. Only its owner sees it. When a
new matter falls on something already there, Tiro says so to its owner and to
nobody else."""

import datetime as dt
import re
import uuid
from typing import Any

from sqlalchemy import or_
from sqlmodel import Session, col, select

from app.bump import rules
from app.bump.models import AgentBump, CalendarItem
from app.content.service import hidden_author_ids, names_for

TYPE = "calendar"
MAX_ITEMS = 500


def listing(session: Session, user_id: uuid.UUID, today: dt.date) -> list[dict[str, Any]]:  # fmt: skip
    since = (today - dt.timedelta(days=62)).isoformat()
    out: list[dict[str, Any]] = [
        {"id": str(i.id), "own": True, "title": i.title, "date": i.date, "s": i.s, "e": None, "peer": None}
        for i in session.exec(
            select(CalendarItem)
            .where(CalendarItem.owner_id == user_id, CalendarItem.date >= since)
            .limit(MAX_ITEMS)
        ).all()
    ]  # fmt: skip
    rows = session.exec(
        select(AgentBump)
        .where(
            or_(
                col(AgentBump.sender_id) == user_id,
                col(AgentBump.recipient_id) == user_id,
            ),
            AgentBump.status == "AGREED",
        )
        .order_by(col(AgentBump.updated_at).desc())
        .limit(MAX_ITEMS)
    ).all()
    hidden = hidden_author_ids(session, user_id) if rows else set()
    met = []
    for bump in rows:
        peer = bump.recipient_id if bump.sender_id == user_id else bump.sender_id
        if peer not in hidden and str((bump.result or {}).get("date") or "") >= since:
            met.append((bump, peer))
    names = names_for(session, user_id, list({p for _, p in met})) if met else {}
    for bump, peer in met:
        name = names[peer][0]
        mine = bump.sender_id == user_id
        r = rules.seen(bump.result or {}, *(("你", name) if mine else (name, "你")))
        what = r.get("title") or "见面"
        out.append(
            {
                "id": str(bump.id), "own": False, "date": r["date"], "s": r.get("s"), "e": r.get("e"),
                "part": r.get("part"),  # 「中午」: nobody named an hour
                "title": what if name in what else f"和{name}{what}",
                "peer": {"user_id": str(peer), "name": names[peer][0]},
            }
        )  # fmt: skip
    return sorted(out, key=lambda x: (x["date"], (rules.span(x) or (-1,))[0]))


def said(item: dict[str, Any], today: dt.date) -> str:
    when = rules.day_words(dt.date.fromisoformat(item["date"]), today)
    if item["s"] is not None:
        when += rules.hour_words(item["s"])
    when += item.get("part") or ""
    gap = "" if item["title"].startswith("有「") else " "
    return f"{when}{gap}{item['title']}"


def clash(
    session: Session, user_id: uuid.UUID, wins: list[dict[str, Any]], today: dt.date,
    skip: uuid.UUID | None = None,
) -> str:  # fmt: skip
    """What this person already has at that time, in words; "" when free."""

    if not wins:
        return ""
    for item in listing(session, user_id, today):
        if item["id"] == str(skip):
            continue
        for w in wins:
            if w["date"] != item["date"]:
                continue
            taken = rules.span(item)
            if taken is None or taken[0] < w["e"] and taken[1] > w["s"]:
                title = item["title"]
                return said({**item, "title": f"有「{title}」"}, today)
    return ""


def wins_of(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [w for i in items if i["kind"] == "time" for w in i["wins"]]


def add(
    session: Session, user_id: uuid.UUID, title: str, date: str, s: int | None
) -> CalendarItem:
    item = CalendarItem(owner_id=user_id, title=title, date=date, s=s)
    session.add(item)
    return item


# ---------- in the chat ----------
_PUT = re.compile(
    r"(?:帮我|请|你)?(?:把)?(?:记|加|放|写|存)(?:一下)?(?:到|进|在|上)?(?:我的?)?(?:日历|日程)(?:里|上|中)?(?:去|吧|一下)?"
)
_SEE = re.compile(
    r"^(?:帮我)?(?:看看|看一下|看下|看|打开)?我的?(?:日历|日程)[。？?！!]*$"
    r"|^我(今天|明天|后天|这周|本周|下周|周末|这周末|最近|接下来)(?:都)?有(?:什么|啥|哪些)(?:安排|日程|约)[了吗呢。？?]*$"
)
_DATE = re.compile(r"(?:(\d{1,2})月)?(\d{1,2})[号日]")
_WORDS = re.compile(
    r"大后天|元旦|今天|今晚|今儿|明天|明晚|明儿|后天|(?:下下|下|这|本)?个?(?:周|星期|礼拜)[一二三四五六日天末]"
)


def _day(text: str, today: dt.date) -> dt.date | None:
    if m := _DATE.search(text):
        month, day = int(m.group(1) or today.month), int(m.group(2))
        for add_months in range(13 if not m.group(1) else 1):
            y, mm = today.year, month + add_months
            y, mm = y + (mm - 1) // 12, (mm - 1) % 12 + 1
            try:
                found = dt.date(y, mm, day)
            except ValueError:
                continue
            if found >= today:
                return found
        try:  # 「1月3日」 said in December
            return dt.date(today.year + 1, month, day)
        except ValueError:
            return None
    if "大后天" in text:
        return today + dt.timedelta(3)
    days = rules.find_days(text, today)
    return days[0] if days else None


def command(
    session: Session, user_id: uuid.UUID, text: str, today: dt.date
) -> tuple[str, dict[str, Any]] | None:
    """「周三下午三点考试，记到日历」 and 「我这周有什么安排」."""

    text = text.strip()
    if len(text) > 120:
        return None
    if m := _SEE.search(text):
        span = m.group(1) or ""
        mon = today - dt.timedelta(days=today.weekday())
        lo, hi = {
            "今天": (today, today),
            "明天": (today + dt.timedelta(1),) * 2,
            "后天": (today + dt.timedelta(2),) * 2,
            "这周": (today, mon + dt.timedelta(6)),
            "本周": (today, mon + dt.timedelta(6)),
            "下周": (mon + dt.timedelta(7), mon + dt.timedelta(13)),
            "周末": (mon + dt.timedelta(5), mon + dt.timedelta(6)),
            "这周末": (mon + dt.timedelta(5), mon + dt.timedelta(6)),
        }.get(span, (today, today + dt.timedelta(30)))
        found = [
            i
            for i in listing(session, user_id, today)
            if lo.isoformat() <= i["date"] <= hi.isoformat()
        ]
        if not found:
            return f"{span or '接下来'}还没有安排。", {"type": TYPE}
        lines = "\n".join("- " + said(i, today) for i in found[:8])
        return f"{span or '接下来'}有这些：\n{lines}", {"type": TYPE}
    if not _PUT.search(text):
        return None
    rest = _PUT.sub("，", text, count=1)
    day = _day(rest, today)
    if day is None:
        return "哪一天？比如：周三下午三点考试，记到日历。", {}
    s, _ = rules.find_hours(rest)
    title = _DATE.sub("", _WORDS.sub("", rules.HOUR.sub("", rest)))
    title = re.sub(r"早上|上午|中午|下午|傍晚|晚上", "", title) if s is not None else title  # fmt: skip
    title = re.sub(
        r"^[，。、：:,\s]*(?:请|帮我|你)*把?(?:我)?(?:要|有个?|得)?|[，。、：:,\s]+$",
        "",
        title,
    )
    title = re.sub(r"[，。、：:,\s]{2,}", "，", title)[:40]
    if not title:
        return "记什么事？比如：周三下午三点考试，记到日历。", {}
    if s is not None and s >= 24 * 60:
        s = None
    had = clash(session, user_id, [{"date": day.isoformat(), "s": s or 0, "e": (s + 60) if s is not None else 0}], today)  # fmt: skip
    item = {"date": day.isoformat(), "s": s, "title": title}
    add(session, user_id, title, day.isoformat(), s)
    return (
        f"记到日历了：{said(item, today)}。" + (f"你{had}，别撞了。" if had else ""),
        {"type": TYPE},
    )  # fmt: skip
