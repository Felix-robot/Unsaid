"""碰一下：只读双方确认过的条目，用程序算出条子。这里不调用 AI，也拿不到任何没确认的内容。"""

# mypy: ignore-errors
import datetime as dt

from app.bump.rules import ONE, TWO, day_words, deed, directed, hour_words, marked


def pref(act):
    act = act or ""
    return (
        20
        if "酒" in act
        else 19
        if any(x in act for x in ("电影", "演出", "唱歌", "脱口秀"))
        else 15
        if any(x in act for x in ("咖啡", "奶茶", "甜品"))
        else 18
        if "吃" in act
        else 15
    )


def _get(items, kind):
    return [i for i in items if i["kind"] == kind]


def _free(items, days):
    t = _get(items, "time")
    wins = (
        [w for i in t for w in i["wins"]]
        if t
        else [{"date": d, "s": 9 * 60, "e": 22 * 60} for d in days]
    )
    for b in (w for i in _get(items, "block") for w in i["wins"]):
        out = []
        for w in wins:
            if w["date"] != b["date"] or b["e"] <= w["s"] or b["s"] >= w["e"]:
                out.append(w)
                continue
            if b["s"] > w["s"]:
                out.append({**w, "e": b["s"]})
            if b["e"] < w["e"]:
                out.append({**w, "s": b["e"]})
        wins = out
    return wins


def common(a, b, now):
    days = [
        (now.date() + dt.timedelta(i)).isoformat()
        for i in range(0 if _get(a, "time") or _get(b, "time") else 1, 8)
    ]
    out = []
    for x in _free(a, days):
        for y in _free(b, days):
            if x["date"] != y["date"]:
                continue
            s, e = max(x["s"], y["s"]), min(x["e"], y["e"])
            if x["date"] < now.date().isoformat():
                continue
            if x["date"] == now.date().isoformat():
                s = max(s, -(-(now.hour * 60 + now.minute + 45) // 30) * 30)
            u = [i["until"] for i in _get(a, "until") + _get(b, "until")]
            if u:
                e = min(e, min(u))
            if e - s >= 60:
                out.append((x["date"], s, e))
    return sorted(set(out))


def has_time(x):
    return bool(_get(x, "time") or _get(x, "block"))


def slot(a, b, now, hour):
    dur = min([i["mins"] for i in _get(a, "last") + _get(b, "last")] or [180])
    c = common(a, b, now)
    if not c:
        return None
    good = [x for x in c if x[1] <= hour * 60 <= x[2] - 90]
    d, s, e = (good or c)[0]
    if good:
        s = hour * 60
    return d, s, min(e, s + dur)


def _open(a, b, d, s):
    """What to say in place of an hour nobody named: "" when only the day was, 「中午」 when that was.
    None: an hour was named, or something they have on makes one necessary."""

    if _get(a, "until") or _get(b, "until") or _get(a, "last") or _get(b, "last"):
        return None
    on = lambda k: [
        w for i in _get(a, k) + _get(b, k) for w in i["wins"] if w["date"] == d
    ]  # noqa: E731
    named, taken = on("time"), on("block")
    if not named:
        return None
    named = [w for w in named if not (w["s"] <= 9 * 60 and w["e"] >= 21 * 60)]
    if not named:
        return None if taken else ""
    if not all(w.get("part") for w in named):
        return None
    w = min((w for w in named if w["s"] <= s < w["e"]), key=lambda w: w["e"] - w["s"], default=None)  # fmt: skip
    if w is None or any(t["s"] < w["e"] and t["e"] > w["s"] for t in taken):
        return None
    return w["part"]


def _echo(x, y):
    """「最想看产品怎么用」 after 「讲产品怎么用」 is the same thing said twice."""

    return any(x[i : i + 4] in y for i in range(max(1, len(x) - 3)))


def meet(a, b, now):
    """a 是发起人"""
    no = {i["act"] for i in _get(a, "noact") + _get(b, "noact")}

    def bad(x):
        return any(n in x or x in n or (len(n) > 2 and n[1:] in x) for n in no)

    A = [i["act"] for i in _get(a, "act") if not bad(i["act"])]
    B = [i["act"] for i in _get(b, "act") if not bad(i["act"])]
    act = (
        next(
            (
                max(x, y, key=len)
                for x in B
                for y in A
                if x[-2:] == y[-2:] or x in y or y in x
            ),
            None,
        )
        or (B or A or [None])[0]
    )
    if not has_time(a) and not has_time(b):
        # 只是想认识、聊聊：不用先定时间
        short = min((i["mins"] for i in _get(a, "last") + _get(b, "last")), default=99)
        if short < 60:  # 「讲三分钟，先看产品」: now, not some day
            first = (A or B or ["聊"])[0]
            rest = [x for x in B if x != first and x[-2:] != first[-2:]]
            rest += [i["text"] for i in _get(b, "detail") + _get(a, "detail")]
            said = [first]
            for x in rest:
                if not any(_echo(x, y) for y in said):
                    said.append(x)
            rest = said[1:]
            how = next(i["text"] for i in _get(a, "last") + _get(b, "last") if i["mins"] == short)  # fmt: skip
            how = how.removeprefix("待").removesuffix("左右")
            return {"ok": True, "must": [first], "notes": rest[1:4], "line": "，".join([first, how, *rest[:1]]) + "。", "sub": "现在就可以开始。", "title": first}  # fmt: skip
        still = next((i["act"] for i in _get(a, "act") if i.get("still") and not bad(i["act"])), None)  # fmt: skip
        if still:  # give it back, say where it stands: nobody has to meet for that
            notes = [i["text"] for i in _get(b, "detail") + _get(a, "detail")][:3]
            return {"ok": True, "must": [still], "notes": notes[1:], "line": "，".join([still, *notes[:1]]) + "。", "sub": "话带到了。" if any(i.get("tell") for i in _get(a, "act")) else "不用另外约时间。", "title": still}  # fmt: skip
        if act and any(w in act for w in ("认识", "聊")):
            return {"ok": True, "must": [act], "notes": [], "line": f"都愿意{act}。", "sub": "先聊起来，要见面再约时间。", "title": act}  # fmt: skip
        return {
            "ok": False,
            "why": "time",
            "line": "你们都愿意见面，还差个时间。",
            "sub": "各自说一个有空的时间就行。",
        }
    t = slot(a, b, now, pref(act))
    if not t:
        return {
            "ok": False,
            "why": "none",
            "line": "这周没凑上。",
            "sub": "可以各自再给一个时间。",
        }
    d, s, e = t
    day = dt.date.fromisoformat(d)
    place = next((i["place"] for i in _get(b, "place") + _get(a, "place")), None)
    part = _open(a, b, d, s)
    if part is not None:
        s = e = None
    when = day_words(day, now.date()) + (hour_words(s) if s is not None else part)
    end = (
        hour_words(e)[2:] + "前结束"
        if s is not None
        and hour_words(e) != hour_words(s)  # five minutes: nothing to say about the end
        and (_get(a, "until") or _get(b, "until") or _get(a, "last") or _get(b, "last"))
        else ""
    )
    line = (
        when
        + "，"
        + (f"在{place}附近" if place else "")
        + (
            act
            if act and (ONE in act or TWO in act)
            else ONE + act  # only the one who asked is on the way home
            if act and act in A and act[0] == "回"
            else f"一起{act}"
            if act
            else "见一面"
        )
        + ("，" + end if end else "")
    )
    notes = list(
        dict.fromkeys(
            i["text"]
            for i in _get(a, "detail")
            + _get(b, "detail")
            + _get(a, "noact")
            + _get(b, "noact")
        )
    )[:4]
    if not place:
        notes.append("地方你们再定")
    return {
        "ok": True,
        "must": [x for x in (when, act or "见", place, end) if x],
        "notes": notes,
        "line": line + "。",
        "sub": f"{day.month} 月 {day.day} 日",
        "date": d,
        "s": s,
        "e": e,
        **({"part": part} if part else {}),
        "title": act or "见面",
    }


def peace(a, b, now):
    if not (_get(a, "peace") and _get(b, "peace")):
        return {
            "ok": False,
            "why": "none",
            "line": "这次先没碰出结果。",
            "sub": "不急。也可以直接找对方聊聊。",
        }
    v = [i["via"] for i in _get(a, "via") + _get(b, "via")]
    via = "meet" if v and set(v) == {"meet"} else "call"
    if has_time(a) or has_time(b):
        t = slot(a, b, now, 20)
    else:
        d = now.date() + dt.timedelta(1 if now.hour >= 22 else 0)
        t = (
            (d.isoformat(), 20 * 60, 21 * 60)
            if now.hour < 19 or now.hour >= 22
            else (d.isoformat(), None, None)
        )
    if not t:
        return {
            "ok": True,
            "line": "你们都想和好。找个时间"
            + ("见一面？" if via == "meet" else "打个电话？"),
            "sub": "",
            "title": "和好",
        }
    day = dt.date.fromisoformat(t[0])
    w = day_words(day, now.date())
    part = _open(a, b, t[0], t[1]) if t[1] is not None else None
    if has_time(a) or has_time(b):
        when = w + (hour_words(t[1]) if part is None else part)
    else:
        when = "今晚" if w == "今天" else w + "晚上"
    r = {
        "ok": True,
        "line": f"你们都想和好，{when}"
        + ("见一面？" if via == "meet" else "打个电话？"),
        "sub": f"{day.month} 月 {day.day} 日",
        "title": "见一面" if via == "meet" else "打个电话",
    }
    if t[1] is not None and (has_time(a) or has_time(b)):
        r.update(date=t[0], s=t[1], e=t[2])
        if part is not None:
            r.update(s=None, e=None, **({"part": part} if part else {}))
    return r


def team(a, b, now):
    """入伙：对方点头就行，时间有就排一次聊，没有就先聊起来"""
    act = next((i["act"] for i in _get(a, "act") + _get(b, "act")), "")
    notes = list(
        dict.fromkeys(i["text"] for i in _get(a, "detail") + _get(b, "detail"))
    )[:4]
    t = slot(a, b, now, 20) if has_time(a) or has_time(b) else None
    if (has_time(a) or has_time(b)) and not t:
        return {"ok": False, "why": "none", "line": "都愿意聊，时间还没凑上。", "sub": "可以各自再给一个时间。"}  # fmt: skip
    what = act or "一起做点事"
    if not t:
        return {"ok": True, "must": [act] if act else [], "notes": notes, "line": f"都愿意聊聊：{what}。", "sub": "先聊清楚，再决定要不要一起。", "title": what}  # fmt: skip
    day = dt.date.fromisoformat(t[0])
    part = _open(a, b, t[0], t[1])
    when = day_words(day, now.date()) + (hour_words(t[1]) if part is None else part)
    return {"ok": True, "must": [x for x in (when, act) if x], "notes": notes, "line": f"{when}，先聊聊{what}。", "sub": f"{day.month} 月 {day.day} 日", "date": t[0], **({"s": t[1], "e": min(t[2], t[1] + 60)} if part is None else {"s": None, "e": None, "part": part}), "title": f"聊聊{what}"}  # fmt: skip


def _named(items, me, you):
    out = []
    for i in items:
        i = dict(i)
        if "act" in i:
            i["act"] = deed(i["act"], me, you)
        if i["kind"] in ("detail", "noact") and directed(i["text"]):
            i["text"] = marked(i["text"], me, you)
        out.append(i)
    return out


def bump(mode, a, b, now):
    a, b = _named(a, ONE, TWO), _named(b, TWO, ONE)
    return {"meet": meet, "team": team, "peace": peace}[mode](a, b, now)
