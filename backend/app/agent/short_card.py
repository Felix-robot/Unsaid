"""A name card says each thing once, in few words, and only what its owner said. The prompt asks for it; this makes sure."""

import re
from typing import Any

HEADLINE, BIO, LINE, TAGS = 30, 40, 30, 5
_BOARDS = {"doing": "summary", "help_wanted": "note", "can_offer": "summary"}
# a choice from a list counts as said only when its own words were
_CHOICES = {
    "找合伙人": "合伙", "招募成员": "招|队友|成员|组队", "找用户": "用户", "求建议": "建议|意见|反馈", "求资源": "资源",
    "探索方向": "方向", "寻找想法": "想法|点子", "组建团队": "组队|团队|队友", "已有项目": "项目",
    "想法": "想法", "验证中": "验证", "开发中": "开发|在做|在写", "已上线": "上线",
}  # fmt: skip


def _pairs(text: str) -> set[str]:
    bare = re.sub(r"[^\w]|_", "", text).lower()
    return {bare[i : i + 2] for i in range(len(bare) - 1)}


def _share(text: str, of: str) -> float:
    mine = _pairs(text)
    return len(mine & _pairs(of)) / len(mine) if mine else 0.0


def _cut(text: str, most: int, said: str) -> str:
    """Whole clauses only. What they wrote word for word stays as long as it is."""

    text = " ".join(text.split()).strip()
    if len(text) <= most or text in said:
        return text
    out = ""
    for part in re.findall(r"[^，。；！？,;!?]+[，。；！？,;!?]?", text):
        if len(out + part.rstrip("，。；,;")) > most:
            break
        out += part
    return out.rstrip("，；,;") or text[:most]


def short_card(patch: dict[str, Any], said: str) -> dict[str, Any]:
    said = " ".join(said.split())
    out = dict(patch)
    seen = ""
    if out.get("headline"):
        out["headline"] = _cut(out["headline"], HEADLINE, "")
        seen = out["headline"]

    def keep(text: Any, most: int, based: float) -> str:
        nonlocal seen
        parts = []
        for part in re.findall(r"[^，。；！？,;!?]+", _cut(str(text or ""), most, said)):
            # said already on this card, or never said at all
            if _share(part, seen) < 0.6 and _share(part, said) >= based:
                parts.append(part.strip())
                seen += "，" + part
        return "，".join(parts)

    cards: dict[str, Any] = {}
    for board, field in _BOARDS.items():
        values = dict((out.get("cards") or {}).get(board) or {})
        line = keep(values.pop(field, ""), LINE, 0.3)
        for key in ("status", "progress"):
            if key in values and not re.search(_CHOICES.get(values[key], "(?!)"), said):
                del values[key]
        for key in ("project", "role"):
            if key in values and _share(str(values[key]), said) < 0.6:
                del values[key]
        if "options" in values:
            values["options"] = [
                o for o in values["options"] or [] if re.search(_CHOICES.get(o, "(?!)"), said)
            ]  # fmt: skip
        if line:
            values[field] = line
        if values := {k: v for k, v in values.items() if v}:
            cards[board] = values
    if "cards" in out:
        out["cards"] = cards
        if not cards:
            del out["cards"]
    if out.get("bio"):
        out["bio"] = keep(out["bio"], BIO, 0.3)
        if not out["bio"]:
            del out["bio"]
    if out.get("tags"):
        out["tags"] = list(dict.fromkeys(out["tags"]))[:TAGS]
    return out
