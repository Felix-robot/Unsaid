"""Tiro 听主人说话。流程：
  1 听  把一句话连同上下文（主人的近况、认识的人、前几句、手上的邀请）交给模型，得到：回什么、要做什么、哪些能带走
  2 查  程序逐条核对：格式、日期、原话里有没有依据、有没有把心事混进去。不合格的丢掉
  3 说  邀请和条子先由程序算出事实，再让模型说得自然；说出来的话必须只含这些事实，否则用现成句式
模型不可用时，1 和 3 都有本地的办法顶上。"""

# mypy: ignore-errors
import datetime as dt
import json
import logging
import random
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import ContextVar
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, model_validator

from app.agent.models import AiTokenUsage
from app.bump import rules as U
from app.core.config import settings
from app.llm.tasks import THINK_ROOM, run_json_task

logger = logging.getLogger(__name__)
MAX_TOKENS = 900


def key():
    return settings.LLM_PROVIDER == "openai"


POOL = ThreadPoolExecutor(20, thread_name_prefix="bump-llm")
THINK = True  # 第一遍带思考（多数 1 到 2 秒）；补问的那遍不带，要的是快
SECOND = 4.0  # 这么久还没回，或者回来的格式不对，再问一遍，谁先合格用谁


def model(system, user, timeout=12, heat=0.3, size=MAX_TOKENS, shape=None):
    """shape：收下模型的 JSON，返回整理好的；不合格就抛错，当成没回。
    DeepSeek 只保证是 JSON，不保证字段对，开了思考还偶尔整段空白，所以格式由程序把关。"""
    used = []

    def ask(think):
        out, tokens = run_json_task(
            system,
            {"message": user},
            lambda _p: {},
            timeout=timeout,
            max_tokens=size + THINK_ROOM if think else size,
            temperature=heat,
            think=think,
        )
        used.append(tokens)
        return shape(out) if shape else out

    end = time.monotonic() + timeout
    calls = [POOL.submit(ask, THINK)]
    left, failed = set(calls), None
    while left:
        room = max(0.0, end - time.monotonic())
        done, left = wait(
            left, min(SECOND, room) if len(calls) == 1 else room, FIRST_COMPLETED
        )
        good = next((f for f in done if f.exception() is None), None)
        if good is not None:
            out = good.result()
            break
        failed = next((f.exception() for f in done), failed)
        if time.monotonic() >= end:
            break
        if len(calls) == 1:
            calls.append(POOL.submit(ask, False))
            left = {*left, calls[1]}
    SPENT.set(SPENT.get() + sum(used))  # 不合格的那遍也花了钱
    if good is None:
        raise failed or TimeoutError("model")
    return out


SPENT = ContextVar("bump_tokens", default=0)


# ---------- 模型回来的东西长什么样 ----------
def _line(v):
    """一句话：不带换行、破折号、代码块和引号壳"""
    if not isinstance(v, str):
        raise ValueError("要一句话")
    v = re.sub(r"\s*(?:—+|–)\s*", "，", " ".join(v.split())).strip("，\"“” ")
    if len(v) > 120 or re.search(r"[{}`*#]|\bp\d+：", v):
        raise ValueError("这句话不能直接给人看")
    return v


def _none(v):
    return None if v in ("", "null", "None") else v


def _list(v):
    return v if isinstance(v, list) else []


Line = Annotated[str, BeforeValidator(_line)]
Texts = Annotated[
    list[str], BeforeValidator(lambda v: [x for x in _list(v) if isinstance(x, str)])
]


class Heard(BaseModel):
    """LISTEN 的回答。take 里每一条再由 rules.clean 按类型核对"""

    say: Annotated[Line, BeforeValidator(lambda v: v or 0)]
    do: Literal["chat", "ask", "draft", "decline", "find"]
    mode: Annotated[
        Literal["meet", "team", "peace"] | None, BeforeValidator(_none)
    ] = None
    who: Annotated[str | None, BeforeValidator(_none)] = None
    take: Annotated[
        list[dict], BeforeValidator(lambda v: [x for x in _list(v) if isinstance(x, dict)])
    ] = []
    keep: Texts = []
    saw: Texts = []
    guess: Texts = []


class Inner(BaseModel):
    """inner.PROMPT 的回答"""

    say: Line = ""
    done: bool = False
    other: bool = False
    saw: Texts = []
    guess: Texts = []
    want: Annotated[str, BeforeValidator(lambda v: v if isinstance(v, str) else "")] = ""

    @model_validator(mode="after")
    def spoke(self):
        if not self.say and not self.other:
            raise ValueError("没有回话")
        return self


def fits(kind):
    return lambda d: kind.model_validate(d).model_dump()


def one_line(field, ok):
    """只要一句话的：取出来，过了 ok 才算"""

    def shape(d):
        line = _line(d.get(field))
        if not ok(line):
            raise ValueError("这句不合格")
        return line

    return shape


# 几处提示词共用：不要 AI 腔（规则来自 humanizer-zh-cn）
PLAIN = """【别写成这样】
- 不用破折号，不用比喻、金句、排比，不用「不是……而是……」「不只是……更是……」。
- 不总结TA的感受，不加感慨：「挺磨人的」「听起来……」「能感觉到……」「这两样一起搁着」都不要。
- 不说「值得」「其实」「慢慢来」「别着急」「没关系」这类安慰套话。没有新东西可说，就短一点。
- 一句能说完就一句。用词跟着TA走，TA没用的大词不要用。"""


def bill(session, user_id):
    """What this turn cost, counted in the daily budgets (app.agent.quota)."""
    if tokens := SPENT.get():
        SPENT.set(0)
        session.add(AiTokenUsage(user_id=user_id, source="BUMP", tokens=tokens))


KINDS = {
    "meet": (
        "want",
        "yes",
        "act",
        "noact",
        "time",
        "block",
        "until",
        "last",
        "place",
        "detail",
    ),
    "peace": ("peace", "via", "time", "block", "detail"),
    "team": ("want", "yes", "act", "time", "block", "until", "last", "place", "detail"),
}
LISTEN = """你是 Tiro，{me}的私人助手，像跟了TA很久的老朋友。TA在对话框里跟你说话，你听懂以后，该聊天就聊天，该办事就去找对方的 Tiro。

【你说话的样子】
像朋友发微信：短、具体、接着TA刚说的往下说，一般 10 到 35 个字。不用「好的呀」「收到」「没问题哦」「作为AI」这类话，不用感叹号堆热情，不夸TA，不分析对方喜不喜欢TA，不劝TA表白。一次最多问一个问题。只能去找对方的 Tiro，别的事（订座、查资料）你做不到，别答应。TA说过的事别再问。

{plain}

【只输出一个 JSON】
{{"say":"你要说的话","do":"chat|ask|draft|decline|find","mode":"meet|team|peace|null","who":"人的编号或 null","take":[],"keep":[],"saw":[],"guess":[]}}
mode：meet 是见面、吃饭、一起玩；team 是拉人入伙，一起做项目、比赛、作业，或请人帮忙做事；peace 是和好、把话说开。
do 怎么选：
- chat：TA只是闲聊、问你问题。
- ask：TA想找人办事，但不知道找谁，或者重名分不清。只有这两种情况才 ask；没说时间、地点、做什么都不用追问，对方可以补。
- find：TA想做一件事但没说找谁。从【认识的人】里挑公开信息对得上的，在 say 里说出名字和理由。
- draft：知道找谁、什么事了，整理出要带去的内容，等TA点头。对方的公开信息里有现成的由头，而TA没说做什么，就在 say 里提一个（「她最近想看展，要不要约这个？」），take 里先不写，等TA答应。这时你还没去，别说「我去说了」，说「你看这样说行吗」「点头我就去」这类意思，换着说。{role}
- decline：TA明确不想去、不想和好。先别替TA回绝，say 里只表示听到了。只是改时间、嫌太晚，不算。

【take：可以带去跟对方 Tiro 商量的事】每条是下面一种，s、e、until 是从零点起的分钟数：
{schema}
- team 时，act 写要一起做的事（「做校园二手小程序」），want 要有；缺什么角色、每周多少时间、有没有报酬、做到哪了，各写一条 detail。
- 细节不要丢。「学校东门那家火锅」写进 act，「别太吵」「AA」「想带个朋友」写成 detail。
- detail 用TA的意思写成短句，不带情绪。
- 有几个时间就写几个 wins。「下午」是 840 到 1080，「晚上」是 1080 到 1320，「中午」660 到 840，「上午」540 到 720，全天 540 到 1320。
- 问句不是事实。「在哪里见」「几点好」说明还没定，不要写成地点或时间，在 say 里接一句就行。
- 没说过的不要写。
- say 里说会带上、会记上的要求，take 里必须有对应的一条 detail（「不想走太多路」写「别走太多路」）。只在 say 里说了等于没带。
- act 和 detail 是说给对方听的：「我」是{me}，「你」是对方。两个人一起做的事直接写（「看展」「吃火锅」）。一方替另一方做、给、借、教、讲的，一定写清谁对谁，照TA的原意：TA说「想让她教我弹吉他」写「你教我弹吉他」，「我教她」写「我教你弹吉他」，「把相机借给她」写「把相机借给你」，「跟她借相机」写「跟你借相机」，「买她那台显示器」写「买你那台显示器」，「想看你们产品怎么用」写「看你们产品怎么用」，「让她来看我演出」写「你来看我的演出」，「加入他的项目」写「加入你的项目」，「带她去我们球队」写「带你去我们球队」，「给她看我拍的照片」写「给你看我拍的照片」。
- 对方为TA做的事（拍照、搬家、还书）是要办的正事，一定写成 act，别只写时间。要见的是对方的朋友、家人，也是找对方，写「见见你的朋友」。
- 答应带着条件的，条件一定写进 detail（「便宜点我就买」写「便宜点就买」，「能带朋友就去」写「想带个朋友」），不能只写答应。要卖东西给对方，act 写「把显示器卖给你」，不要只写「看显示器」。
- 看、听、学是TA要的，讲、教、演示是对方做的，别对调；TA说不要的，写成 noact 或带「不」的 detail，别漏掉「不」「别」。

【keep：只留在你这里的】TA不会想让对方知道的：喜欢、想念、担心、面子、情绪、对别人的评价和旧账（「TA欠我一顿」），还有理由和自己的难处（加班、补觉、没钱、身体、被拒、挂科）。用TA的原话，每条不超过 30 字。
- 一句话里又有事实又有理由，就拆开：「周六加班去不了」→ take 里 block 周六，keep 里「周六加班」。
- 拿不准的放 keep，并且绝不在 take 里暗示。
- say 里可以提 keep 的内容，因为只有TA自己看得到。

【saw 和 guess：TA在反复琢磨对方时才用】
比如「TA六小时没回，是不是烦我了」。saw 写确实发生了的（「六小时没回」），guess 写TA猜的（「烦我了」），都用TA的原话。say 里不说谁对谁错，不替对方解释，最多提一句要不要你去问。平时两个都留空。
关系说不清就让它说不清。不替TA定义你们算什么，不催TA往前走，也不劝TA放下。

【例子】今天是周六 2026-12-26。认识的人：p1 小满
TA：想约小满周日去看浦东那个埃及展，其实是想多跟她待会儿，别约太早我起不来
{{"say":"就约周日十一点以后看展，你点头我就去。想多待会儿这句我自己留着。","do":"draft","mode":"meet","who":"p1","take":[{{"kind":"want"}},{{"kind":"act","act":"看浦东的埃及展"}},{{"kind":"time","wins":[{{"date":"2026-12-27","s":660,"e":1320}}]}}],"keep":["想多跟她待会儿","太早起不来"]}}
TA：我们在哪里见比较好啊，对了我不喝酒
{{"say":"地方等时间定了再说，我先把不喝酒带上。","do":"draft","mode":"meet","who":"p1","take":[（原来的几条照抄）,{{"kind":"noact","act":"喝酒"}}],"keep":[（原来的照抄）]}}"""
SCHEMA = """{"kind":"want"} 想见面    {"kind":"yes"} 答应见面    {"kind":"act","act":"做什么，18 字内"}    {"kind":"noact","act":"不想做什么"}
{"kind":"time","wins":[{"date":"YYYY-MM-DD","s":840,"e":1080}]} 有空    {"kind":"block","wins":[同上]} 没空    {"kind":"until","until":1200} 最晚几点结束，「别太晚」是 1200    {"kind":"last","mins":60} 只能待多久、讲多久，三分钟就是 3
{"kind":"place","place":"具体地名"}    {"kind":"detail","text":"别的要求，24 字内"}
{"kind":"peace"} 想和好、不气了（mode 是 peace 时）    {"kind":"via","via":"call 或 meet"} 想打电话还是当面说"""


def based(v, text):
    """这几个字在原话或上下文里有没有依据"""
    v = re.sub(r"[^\w\u4e00-\u9fff]|你们?|我(?!们)|^请|^帮忙|TA", "", v)
    return not v or sum(c in text for c in v) / len(v) >= 0.6


def _to_you(x, name):
    """模型写成了对方的名字或 TA，都是「你」"""
    for k in ("act", "text"):
        if isinstance(x.get(k), str):
            x[k] = re.sub(r"(?:%sTA|她|(?<![吉其排])他)(?!们|人)" % (re.escape(name) + "|" if name else ""), "你", x[k])  # fmt: skip


KIN = re.compile(
    r"我的?(?:[高初大][中学]|小学|前|女|男|大学)?(?:室友|舍友|同学|同桌|同事|朋友|闺蜜|哥们|兄弟|表?[姐妹哥弟]|堂?[姐妹哥弟]|前任|对象|女友|男友|导师|老师|学[长姐弟妹]|师[兄姐弟妹]|搭档|老板|邻居|队友|妈|爸)"
)
_TOWARD = "还给|借给|送给|卖给|还|借|给|教|帮|陪|送|接|替|请|带"


def unswap(v, text, name):
    """TA说「还我那本书」，模型写成「还你那本书」：按原话换回来。原话两个方向都有就不动"""
    who = "TA|她|他|你" + ("|" + re.escape(name) if name else "")
    text = KIN.sub("" if name else "TA", text)  # 「陪我同学小满」 不是陪我
    for m in re.finditer(rf"({_TOWARD})(你|我)(?!们)", v):
        verb = m.group(1)
        me = re.search(verb + "我(?!们)", text)
        them = re.search(rf"{verb}(?:{who})(?!们|人)", text)
        if bool(me) != bool(them) and (m.group(2) == "你") == bool(me):
            return v.translate(str.maketrans("你我", "我你"))
    return v


def checked(d, mode, text, near, today, own=None, name=""):
    """own: 答复别人时，要求只能出自这个人自己的话，不能替TA答应对方的条件"""
    take, private = [], []
    try:
        raw = U.fix_days(d.get("take") or [], text, today)
    except ValueError, KeyError, TypeError, AttributeError:
        raw = d.get("take") or []
    for x in raw:
        try:
            if x.get("kind") not in KINDS[mode]:
                continue
            _to_you(x, name)
            if x.get("kind") == "act" and (v := unswap(str(x.get("act")), text, name)) != x.get("act"):  # fmt: skip
                x["act"] = v
                d["say"] = "你看这样说行吗？点头我就去。"  # 它那句多半也说反了
            # 「想听TA怎么讲隐私」 不是「我想讲隐私」
            if (
                x.get("kind") == "act"
                and re.match("讲|演示|介绍|教", str(x.get("act")))
                and "你" not in x["act"]
                and re.search(r"(?:想|要|来|先)(?:听|看|学)", text)
            ):
                x["act"] = "听你" + x["act"]
            it = U.clean(x, today)
            v = (
                it.get("act")
                or it.get("place")
                or (it["text"] if it["kind"] == "detail" else "")
            )
            if not based(v, own if own and it["kind"] in ("detail", "noact") else text + near):
                continue
            # 没说待多久就不写，模型会自己补一个「一小时」
            if it["kind"] == "last" and not re.search(
                "小时|分钟|钟头|一会|半天", text + near
            ):
                continue
            if it not in take:
                take.append(it)
        except ValueError, KeyError, TypeError, AttributeError:
            words = str(x.get("text") or "") if isinstance(x, dict) else ""
            if words and U.SENSITIVE.search(words) and based(words, text):
                private.append(words)  # 不带去，也别丢了
            continue
    # 「不要太远」「能不能叫上周然」 说了却没写进来的，补上
    if take and mode != "peace":
        got = "".join(str(i["text"]) for i in take) + "".join(
            str(k) for k in d.get("keep") or []
        )
        for c in re.split(r"[，。；！？!?,;\n]", text):
            c = re.sub(r"^(?:不过|但是?|那|就|也)", "", c.strip())
            if (
                re.match(r"别|不要|能不能|可不可以|可以不可以", c)
                and 3 <= len(c) <= 14
                and not re.search(r"我|说|提|告诉|知道|晚|早|问|TA|他|她", c)
                and not U.SENSITIVE.search(c)
                and sum(x in got for x in c) / len(c) < 0.7
                and not U.by_rules(c, mode, today)["take"]
            ):
                take.append(U.clean({"kind": "detail", "text": c}, today))
    seen = {i["text"] for i in take}
    keep = [
        str(k).strip()[:60]
        for k in [*(d.get("keep") or []), *private]
        if str(k).strip()
    ]
    return take, [
        {"kind": "note", "text": k} for k in dict.fromkeys(keep) if k not in seen
    ][:8]


APART = "先把看到的和猜的分开放。想知道的话，我可以去问一句。"
GUESS = re.compile(r"是不是|会不会|肯定|大概|应该是|可能|估计|难道|好像|觉得(他|她|TA)")


TEAMY = re.compile(
    r"组队|队友|入伙|合伙|合作|项目|比赛|大作业|小程序|招(人|募|个)|缺(个|人|一)|前端|后端|算法|设计师|产品经理|帮(我|忙)(做|写|改|看)|创业|实验室"
)


def sure(take, mode, text, today):
    """模型偶尔漏掉明说的时间或「想说开」，用程序认出来的补上"""
    r = U.by_rules(text, mode, today)
    if r["no"]:
        return take
    miss = ("peace",) if mode == "peace" else ("time",)
    have = {i["kind"] for i in take}
    if have & {*miss, "block"}:
        return take
    return take + [i for i in r["take"] if i["kind"] in miss]


def is_team(text):
    """拉人做一件事，不是约见面：说了行当，或者说清了一起做什么"""
    return bool(TEAMY.search(text)) or (
        "找" in text
        and any(i["kind"] == "act" for i in U.team_need(text, dt.date.today()))
    )


def split_guess(text, c):
    """在琢磨对方：分成发生了的和猜的"""
    if not re.search(
        r"他|她|TA|ta|对方|" + "|".join(re.escape(p["name"]) for p in c["people"])
        if c["people"]
        else r"他|她|TA|ta|对方",
        text,
    ):
        return None
    cs = [x.strip() for x in re.split(r"[，。；！？!?,;\n]", text) if x.strip()]
    g = [x for x in cs if GUESS.search(x)]
    s = [x for x in cs if x not in g and re.search(r"没|不|只|才|又|了|说|回|看", x)]
    return (
        {"saw": s[:3], "guess": g[:3]}
        if g and s and not re.search(r"约|和好", text)
        else None
    )


def by_model(text, c, today):
    ids = {f"p{i + 1}": p for i, p in enumerate(c["people"][:40])}
    back = {p["id"]: k for k, p in ids.items()}
    deal, draft = c.get("deal"), c.get("draft")
    mode = (deal or draft or {}).get("mode")
    role = (
        "这次是在回复别人的邀请，愿意去就 draft，mode 和 who 照邀请的写，答应了要有 yes。"
        if deal
        else ""
    )
    sys = LISTEN.format(me=c["me"], role=role, schema=SCHEMA, plain=PLAIN)
    cal = "，".join(
        f"{'下' * (((today + dt.timedelta(i)) - (today - dt.timedelta(today.weekday()))).days // 7)}"
        f"周{U.DAYS[(today + dt.timedelta(i)).weekday()]} {today + dt.timedelta(i)}"
        for i in range(14)
    )
    near = "；".join(x["t"] for x in c.get("turns", [])) + "；".join(
        m["text"] for m in c.get("memory", [])
    )
    u = [
        f"【现在】{today} 周{U.DAYS[today.weekday()]} {c.get('clock', '')}。日期对照：{cal}",
        "【你记得的】"
        + (
            "\n".join(
                f"m{i + 1} [{m['kind']}] {m['text']}"
                for i, m in enumerate(c.get("memory", []))
            )
            or "还没有"
        ),
        "【认识的人】"
        + (
            "\n".join(
                f"{k} {p['name']}：{'，'.join(p['pub']) or '没公开近况'}"
                for k, p in ids.items()
            )
            or "还没有"
        ),
    ]
    if deal:
        u.append(
            f"【手上的邀请】来自 {back.get(deal['other'], '')} {deal['name']}：{deal['line']}"
        )
        near += deal["line"]
    if draft:
        u.append(
            "【正在整理的，还没发】"
            + json.dumps(
                {
                    "who": back.get(draft.get("who")),
                    "mode": draft["mode"],
                    "take": draft["take"],
                    "keep": draft["keep"],
                },
                ensure_ascii=False,
            )
            + "\nTA这句如果是补充或修改，输出改完后的完整一份。"
        )
        near += json.dumps(draft, ensure_ascii=False)
    for p in c["people"]:
        near += "".join(p["pub"])
    if c.get("turns"):
        u.append(
            "【刚才说的】\n"
            + "\n".join(
                ("TA：" if x["r"] == "me" else "你：") + x["t"] for x in c["turns"][-8:]
            )
        )
    u.append("【TA现在说】" + text)
    d = model(sys, "\n".join(u), shape=fits(Heard))
    for x in d.get("take") or []:  # act 是TA说给对方听的，自己的名字就是「我」
        if isinstance(x, dict) and isinstance(x.get("act"), str) and len(c["me"]) > 1:
            v = x["act"].replace(c["me"], "我")
            x["act"] = re.sub(r"我们(?=球队|社团|学校|公司|班|宿舍|实验室|家|乐队)", "我", v)  # fmt: skip
    do = (
        d.get("do")
        if d.get("do") in ("chat", "ask", "draft", "decline", "find")
        else "chat"
    )
    m = mode or (
        d.get("mode") if d.get("mode") in ("meet", "team", "peace") else "meet"
    )
    who = (
        deal["other"]
        if deal
        else (ids.get(d.get("who")) or {}).get("id") or (draft or {}).get("who")
    )
    take, keep = checked(
        d, m, text, near, today,
        text + json.dumps(draft or {}, ensure_ascii=False) if deal else None,
        next((p["name"] for p in c["people"] if p["id"] == who), ""),
    )  # fmt: skip
    say = re.sub(
        r"\bp\d+\b",
        lambda x: ids.get(x.group(), {"name": ""})["name"],
        str(d.get("say") or ""),
    ).strip()[:120]
    if not say:
        raise ValueError("没有回话")
    if who and not draft and do in ("draft", "ask"):
        take = sure(take, m, text, today)
        if m == "peace" and any(i["kind"] == "peace" for i in take):
            do = "draft"
    # 找谁、什么事都有了，不用再追问，对方可以补
    if do == "ask" and who and any(i["kind"] in ("act", "peace") for i in take):
        do = "draft"
    if do == "draft":  # 还没点头，没有去
        say = re.sub(r"(?:那|行，)?我(?:这|现在)就(?:去|回)[^，。？]*", "你点头我就去", say)
    if not re.search("[她他]", text):  # 没说过是男是女
        say = re.sub(r"(?<![吉其排])[她他](?!们|人)", "TA", say)
    if do == "draft" and not take:
        do = "ask"
    if do == "draft" and not who:
        do = "ask"
    opts = (
        [p["id"] for p in c["people"] if p["name"] in say][:6]
        if do in ("ask", "find")
        else []
    )
    f = lambda k: [
        str(x)[:40] for x in d.get(k) or [] if isinstance(x, str) and based(x, text)
    ][:3]
    saw, guess = f("saw"), f("guess")
    if do == "chat" and not (guess or deal or draft) and (g := split_guess(text, c)):
        saw, guess = g["saw"], g["guess"]
    if (
        do == "chat"
        and guess
        and (
            re.search("大概|多半|肯定|应该|可能|不是", say)  # 不替对方下结论
            or any(
                x not in text
                for x in re.findall(
                    r"[\d一二两三四五六七八九十半]+(?:个)?(?:小时|天|分钟|周|次|条)",
                    say,
                )
            )
        )
    ):
        say = APART  # 说了TA没说过的数
    return {
        "say": say,
        "do": do,
        "mode": m,
        "who": who,
        "take": take,
        "keep": keep,
        "options": opts,
        "split": {"saw": saw, "guess": guess} if guess and do == "chat" else None,
    }


pick = random.choice


def merge(old, new):
    """后说的盖过先说的：说了新时间就换掉旧时间，其余保留"""
    has = {i["kind"] for i in new}
    if "time" in has:
        has.add("block")
    if "act" in has:
        has.discard("noact")
    single = {"act", "time", "block", "until", "last", "place", "via"}
    return [
        i
        for i in old
        if not (i["kind"] in has and i["kind"] in single) and i not in new
    ] + new


def by_rules(text, c, today):
    deal, draft, people = c.get("deal"), c.get("draft"), c["people"]
    who = deal["other"] if deal else (draft or {}).get("who")
    named = [
        p
        for p in people
        if p["name"] in text or (len(p["name"]) > 2 and p["name"][1:] in text)
    ]
    if not deal and len(named) == 1:
        who = named[0]["id"]
    bare = text
    for p in named:
        bare = bare.replace(p["name"], "TA")
    mode = (deal or draft or {}).get("mode") or (
        "peace"
        if re.search(
            r"和好|和解|道歉|吵架|不想吵|冷战|不气了|不生气|消气|对不起|说开|翻篇", text
        )
        else "team"
        if is_team(text)
        else "meet"
    )
    g = None if deal or draft else split_guess(text, c)
    if g:
        return {
            "mode": mode,
            "who": who,
            "take": [],
            "keep": [],
            "options": [who] if who else [],
            "do": "chat",
            "split": g,
            "say": pick(
                [
                    "先分开放。猜的那半，问一句才知道。",
                    "这两样别混着想。想知道的话，我可以去问一句。",
                ]
            ),
        }
    r = U.by_rules(bare, mode, today, U.find_days(deal["line"], today) if deal else [])
    take, keep, no = r["take"], r["keep"], r["no"]
    out = {"mode": mode, "who": who, "take": take, "keep": keep, "options": []}
    name = next(
        (p["name"] for p in people if p["id"] == who), deal["name"] if deal else "对方"
    )
    if no and deal:
        return {
            **out,
            "do": "decline",
            "say": pick(["那就不去。要不要解释一句，你定。", "行，不去就不去。"]),
        }
    wants = any(
        i["kind"]
        in (
            "want",
            "yes",
            "act",
            "time",
            "peace",
            "via",
            "place",
            "until",
            "last",
            "noact",
            "block",
            "detail",
        )
        for i in take
    )
    ask_find = re.search(
        r"谁(想|要|有空|也|能|会)|有没有人|找(个)?人|一起(去)?(?=.{0,8}(吗|么|？|\?))",
        text,
    )
    if draft or deal:
        if not take and not keep:
            return {
                **out,
                "do": "chat",
                "say": pick(
                    [
                        "地方、时间没定也行，碰的时候再说。",
                        "这个我先记着，还有要补的吗？",
                    ]
                ),
            }
        old = draft or {"take": [], "keep": []}
        out["take"] = merge(old["take"], take)
        have = {k["text"] for k in keep}
        out["keep"] = [k for k in old["keep"] if k["text"] not in have] + keep
        if (
            deal
            and mode in ("meet", "team")
            and not any(i["kind"] == "yes" for i in out["take"])
            and any(i["kind"] in ("time", "want", "act") for i in out["take"])
        ):
            out["take"].insert(0, U.clean({"kind": "yes"}, today))
        if not out["take"]:
            return {
                **out,
                "do": "ask",
                "say": "这句我留着，不跟" + name + "说。那你想去吗？"
                if mode in ("meet", "team")
                else "这句我留着。那你想和好吗？",
            }
        return {
            **out,
            "do": "draft",
            "say": pick(["改好了，你看一眼。", "加上了。"])
            if draft
            else pick(["这么回行吗？", "你点头，我就这么跟" + name + "的 Tiro 说。"])
            + ("别的我自己留着。" if keep else ""),
        }
    if ask_find or (wants and not who):
        acts = [i["act"] for i in take if i["kind"] == "act"]
        hit = [
            p for p in people if acts and any(a[-2:] in "".join(p["pub"]) for a in acts)
        ]
        if hit:
            return {
                **out,
                "do": "find",
                "options": [p["id"] for p in hit[:6]],
                "say": "、".join(p["name"] for p in hit[:3])
                + f"也想{acts[0]}。要我去问哪个？",
            }
        if not people:
            return {
                **out,
                "do": "ask",
                "say": "我现在还不认识别人。关注 TA，或者拉个群让见到的人扫码进来。",
            }
        if ask_find or wants:
            return {
                **out,
                "do": "ask",
                "options": [p["id"] for p in people[:6]],
                "say": "想找谁？",
            }
    if who and (wants or re.search("约|见|找|聊|问|喊|叫上|拉|入伙|邀请", text)):
        if not take:
            out["take"] = [
                U.clean({"kind": "peace" if mode == "peace" else "want"}, today)
            ]
        elif mode in ("meet", "team") and not any(i["kind"] == "want" for i in take):
            take.insert(0, U.clean({"kind": "want"}, today))
        if mode == "peace" and not any(i["kind"] == "peace" for i in out["take"]):
            out["take"].insert(0, U.clean({"kind": "peace"}, today))
        t = (
            ""
            if mode == "peace" or any(i["kind"] == "time" for i in out["take"])
            else "没说时间，我让" + name + "挑。"
        )
        wish = next(
            (
                t[3:]
                for p in people
                if p["id"] == who and mode == "meet"
                for t in p["pub"]
                if t.startswith("最近想")
            ),
            None,
        )
        if wish and not any(i["kind"] == "act" for i in out["take"]):
            t = f"TA 说最近想{wish}，要约这个就跟我说一声。"
        return {
            **out,
            "do": "draft",
            "say": pick(
                [f"这样跟{name}的 Tiro 说行吗？", f"你点头，我就去找{name}的 Tiro。"]
            )
            + (pick(["那句心里话我留着。", "别的我不提。"]) if keep else "")
            + t,
        }
    if re.search("你(是谁|能干|会什么|能做)", text):
        say = "想约谁、想跟谁把话说开，跟我说就行。我去找对方的 Tiro，成了回来告诉你。"
    elif re.search("^(你好|hi|hello|嗨|在吗|哈喽)", text, re.I):
        say = pick(["在。今天想找谁？", "在呢，有事直说。"])
    elif keep or take:
        say = pick(
            ["听到了，这句我只自己留着。是想找谁说吗？", "嗯，我记着。想让我去找谁吗？"]
        )
    else:
        say = "嗯。想让我去找谁的话，直接说名字。"
    return {**out, "do": "chat", "take": [], "keep": [], "say": say}


def heard(text, c, today):
    text = text.strip()[:400]
    if key():
        try:
            return {**by_model(text, c, today), "by": "model"}
        except Exception as ex:
            logger.warning("bump listen fell back to rules: %s", type(ex).__name__)
    return {**by_rules(text, c, today), "by": "rules"}


# ---------- 说得自然一点 ----------
SPEAK = """把下面的事实说成一句中文，像朋友在微信里转告一件事，平实，不套话。只输出 JSON：{"line":"..."}。
要求：不超过 %d 字；标了「原样」的词必须一字不改地出现；写着「没定」「无」的不要提；不添加任何别的事、理由、情绪、语气评价；不用感叹号、不用表情、不用破折号，不用「诚邀」「期待」「方便的话」「一起探索」。
%s"""
TIMEY = re.compile(
    r"(?:下?周[一二三四五六日天末])|今天|今晚|明天|明晚|后天|上午|中午|下午|晚上|早上|傍晚|(?:十[一二]?|[一二两三四五六七八九]|\d+)点半?|\d+"
)


WHY_NO = re.compile(
    r"(为什么|为啥|为何|怎么|凭什么|原因|到底|是不是|真的?).{0,10}(拒绝|不来|不去|不方便|不想|不约|不肯|不愿|没空|推掉|推了|讨厌|烦我)"
    r"|(拒绝|不来|不去|不方便|不想|不约|不肯|不愿|没空|推掉).{0,8}(为什么|为啥|原因|到底|是不是|真的?)"
)
NO_WHY = "我只知道这次没成。原因我不去问，也不猜。想换个时间，或者换件事，跟我说。"


def listen(text, c, today):
    # 被拒以后：不替TA去问为什么，不然谁还敢说不
    if c.get("declined") and not c.get("deal") and WHY_NO.search(text):
        return {"do": "chat", "mode": None, "who": None, "take": [], "keep": [], "say": NO_WHY, "by": "rules"}  # fmt: skip
    out = heard(text, c, today)
    if not c.get("deal"):  # 「行，那就看展」 is said to me, not an answer to anyone
        out["take"] = [i for i in out["take"] if i["kind"] != "yes"]
        # 只是在琢磨对方：一定分成看到的和猜的，不由模型决定，也不替对方解释
        g = None if c.get("draft") else split_guess(text, c)
        if (
            g
            and not (out["do"] == "chat" and out.get("split"))
            and not re.search("问问|问一|去问|帮我|想叫|想找", text)
        ):
            out.update(do="chat", take=[], keep=[], split=g, say=APART)
        if out.get("split"):
            out["take"] = []
    return out


def honest(line, must, facts, size):
    if (
        not line
        or len(line) > size
        or any(m not in line for m in must)
        or U.SENSITIVE.search(line)
        or re.search(r"[!！\n]|其实|好像|可能是", line)
    ):
        return False
    if any(w not in facts for w in TIMEY.findall(line)):
        return False
    return not any(re.search(p, line) and not re.search(p, facts) for _, p in U.ACTS)


def speak(what, must, facts, size, plain):
    if key():
        try:
            line = model(
                SPEAK % (size, what),
                "事实：" + facts + "\n原样：" + "、".join(must),
                timeout=8,
                heat=0.8,
                size=120,
                shape=one_line("line", lambda v: honest(v, must, facts + "".join(must), size)),
            )
            return line if line[-1] in "。？?" else line + "。"
        except Exception:
            logger.info("bump speak: plain wording used")
    return plain


def invite(name, mode, items, today):
    """对方的 Tiro 转告的那句话"""
    if mode == "peace":
        return speak(
            "这是 Tiro 转告主人：有人想跟TA把前两天的事说开。",
            [name],
            f"{name}想跟你把前两天的事说开",
            34,
            pick(
                [
                    f"{name}想跟你把前两天的事说开。",
                    f"{name}想聊聊前两天的事，把它说开。",
                ]
            ),
        )
    day = "、".join(
        U.win_words(w, today)
        for i in items
        if i["kind"] == "time"
        for w in i["wins"][:2]
    )
    act = next((i["act"] for i in items if i["kind"] == "act"), "")
    place = next((i["place"] for i in items if i["kind"] == "place"), "")
    det = "，".join(i["text"] for i in items if i["kind"] in ("detail", "noact"))
    # how long it takes decides whether one can say yes
    long = next((U.label(i, today) for i in items if i["kind"] == "last"), "")
    long = "大概" + long.removeprefix("待").removesuffix("左右") if long else ""
    if mode == "team" and U.directed(act + det) and not act.startswith("帮忙"):
        to = lambda v: re.sub(r"我(?!们)", "TA", v)
        ask = "请" + act if act.startswith("你") else act or "找你一起做件事"
        return f"{name}想{to(ask)}，" + (f"{to(det)}，" if det else "") + (f"{day}，" if day else "") + "方便吗？"  # fmt: skip
    if mode == "team":
        what = act or "做点事"
        if what.startswith("帮忙"):
            ask = f"{name}想请你{what}，"
        else:
            ask = f"{name}想{what}，" if act else f"{name}有件事想找你一起做，"
        plain = (
            ask
            + (f"{det}，" if det else "")
            + "想问你愿不愿意聊聊"
            + (f"，{day}有空" if day else "")
            + "。"
        )
        return speak(
            "这是 Tiro 转告主人：谁想拉 TA 一起做什么，缺什么。",
            [x for x in (name, "请你" + act if act.startswith("帮忙") else act) if x],
            f"{name}想问你愿不愿意{'' if what.startswith('帮忙') else '一起'}：{what}；情况：{det or '无'}；聊的时间：{day or '没定'}",
            90,
            plain,
        )
    if U.directed(act) and not act.startswith("帮忙") or re.search(r"我(?!们)", det):
        # 谁对谁做的事只用现成句式：换个说法就可能说反
        to = lambda v: re.sub(r"我(?!们)", "TA", v)
        ask = ("请" + act if act.startswith("你") else act) if act else "跟你见个面"
        ask = ask if U.directed(act) or not act else f"约你{act}"
        return f"{name}想{to(ask)}，" + (f"{to(det)}，" if det else "") + (f"{long}，" if long else "") + (f"{day}，" if day else "") + (f"在{place}附近，" if place else "") + "方便吗？"  # fmt: skip
    if act.startswith("帮忙"):
        return f"{name}想请你{act}" + (f"，{long}" if long else "") + (f"，{day}有空" if day else "") + (f"。{det}" if det else "") + "。"  # fmt: skip
    core = f"{day}{'去' if act and day else ''}{act}" if act else f"{day}见个面"
    plain = (
        pick(
            [
                f"{name}想约你{core}",
                f"{name}问你要不要{core}" if act else f"{name}想跟你{core}",
            ]
        )
        + (f"，在{place}附近" if place else "")
        + (f"。{det}" if det else "")
        + "。"
    )
    must = [x for x in (name, *day.split("、"), act, place) if x]
    line = speak(
        "这是 Tiro 转告主人：谁想约TA做什么。",
        must,
        f"{name}想约你见面；时间：{day or '没定'}；做什么：{act or '没定'}；地点：{place or '没定'}；要求：{det or '无'}",
        64,
        plain,
    )
    if long and long.removeprefix("大概") not in line:
        line = f"{line.rstrip('。？?')}，{long}{line[-1]}"
    return line
