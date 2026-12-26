"""条目的格式、时间说法和本地规则。拿去碰的每一条都由 clean() 按格式重新写成文字。"""

# mypy: ignore-errors
import datetime as dt
import re

DAYS = "一二三四五六日"
NUM = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "十一": 11,
    "十二": 12,
}
CN = {
    1: "一",
    2: "两",
    3: "三",
    4: "四",
    5: "五",
    6: "六",
    7: "七",
    8: "八",
    9: "九",
    10: "十",
    11: "十一",
    12: "十二",
}
PARTS = {
    "早上": (8, 12),
    "上午": (9, 12),
    "中午": (11, 14),
    "下午": (14, 18),
    "傍晚": (17, 20),
    "晚上": (18, 22),
    "晚": (18, 22),
}
SENSITIVE = re.compile(
    r"喜欢(?!看|吃|喝|玩|逛|下午|上午|晚上|周|出门)|爱上|爱她|爱他|暗恋|心动|怕|担心|尴尬|丢脸|面子|紧张|吃醋|委屈|讨厌|难过|想她|想他|分手|前任|没钱|手头紧|抑郁|低头|被拒|丢人|挂科|挂了科|失业|被裁|没考上|落榜"
)
DANGER = re.compile(
    r"自杀|不想活|活不下去|想死(?!你)|自残|割腕|伤害自己|跟踪我|威胁我|打我(?!电话|手机|微信|语音)|家暴|强迫我|杀了"
)
# anywhere in the chat, so narrower than DANGER. Not 「尴尬得想死」「想死你了」「想死磕这道题」「在跟踪项目进度」,
# nor writing about the subject.
_ABOUT = re.compile(
    r"论文|提纲|文章|班会|稿|新闻|报道|小说|剧本|讲座|防止|预防|研究|课题"
)
_HARM = re.compile(
    r"(想|要|打算|试过)(去)?(自杀|自残|割腕|伤害自己)|不想活了?(?=$|[，。！!…,.、\s]|了|下去)|活不下去"
    r"|(?<![得到])想死(?=$|[，。！!…,.、\s]|了(?!我)|算了)"
    r"|(割|划)(了|过)?(自己的?)?(手?腕)|(想|要|准备|打算)[^，。]{0,4}从?[^，。]{0,4}(楼|桥|天台|阳台|窗)[^，。]{0,3}跳(?!绳|舞|伞|水)|(想|要|准备|打算)跳(楼|桥|河|江)"
    r"|活着?(真|也|都|好|太)?(没有?|无)(什么)?(意思|意义|劲)|结束(自己|生命|这条命|这一生)|(死|走)了(算了|就好了|是不是就)|轻生|了结自己"
    r"|(安眠药|药)[^。]{0,8}(一了百了|不(想|用)醒|睡过去)|(吞|吃)了?(一整?瓶|一把|很多|好多)(安眠)?药|不想(再)?醒(过)?来(?!上|去)|遗书"
)
_THREAT = re.compile(
    r"(被|有人|他|她|TA|ta|一直|老是|在)跟踪我|被(人|他|她)?跟踪|(?<!不)威胁我|被家暴|家暴我|强迫我(发生|和他|跟他|和她|跟她|做那)|动手打我"
)


def day_of(word, today):
    """「周四」「下周四」是哪天。周六说的下周四就是再过五天那个"""
    m = re.search(r"(下下|下|这|本)?(?:个)?(?:周|星期|礼拜)([一二三四五六日天])", word)
    i = "一二三四五六日".index(m.group(2).replace("天", "日"))
    monday = today - dt.timedelta(today.weekday())
    if m.group(1) in ("下", "下下"):
        return monday + dt.timedelta(7 * len(m.group(1)) + i)
    d = monday + dt.timedelta(i)
    return d if d >= today else d + dt.timedelta(7)


def fix_days(items, text, today):
    """星期几由程序算。模型常把周末说的「下周四」多推一周。只说了「中午」没说几点的，也在这里记下"""
    said = {
        d.weekday(): d
        for w in re.findall(
            r"(?:下下|下|这|本)?个?(?:周|星期|礼拜)[一二三四五六日天]", text
        )
        for d in [day_of(w, today)]
    }
    out = []
    for i in items:
        if i.get("kind") in ("time", "block"):
            wins = []
            for w in i.get("wins") or []:
                d = dt.date.fromisoformat(str(w["date"]))
                right = said.get(d.weekday())
                if right and abs((right - d).days) in (7, 14):
                    w = {**w, "date": right.isoformat()}
                wins.append({**w, "part": part_said(text, w.get("s"), w.get("e"))})
            i = {**i, "wins": wins}
        out.append(i)
    return out


def harm(text):
    return bool(_HARM.search(text) and not _ABOUT.search(text))


def threat(text):
    return bool(_THREAT.search(text) and not _ABOUT.search(text))


HELP = "先不管别的事。你现在安全吗？身边有没有能马上陪你的人？可以打 12356（心理援助热线，24 小时），情况紧急就打 120 或 110。"
CALL = "这种事我不替你传话。先保证自己安全：离开那个人在的地方，跟信得过的人说一声；有危险就打 110。聊天记录先别删。"
ACTS = [
    ("认识一下", "认识(一下|下)"),
    ("看展", "看(个|场)?展|展览|美术馆|博物馆"),
    ("看电影", "电影"),
    ("吃火锅", "火锅"),
    ("吃烧烤", "烧烤|烤肉"),
    ("吃日料", "日料|寿司"),
    ("喝咖啡", "咖啡"),
    ("喝奶茶", "奶茶"),
    ("喝酒", "喝酒|酒吧|小酌|喝一杯|喝两杯"),
    ("散步", "散步|散散步|走走|遛弯"),
    ("逛街", "逛街|逛逛|商场"),
    ("爬山", "爬山|徒步"),
    ("打羽毛球", "羽毛球"),
    ("打篮球", "篮球|打球"),
    ("吃甜品", "甜品|蛋糕|甜点"),
    ("看脱口秀", "脱口秀"),
    ("唱歌", "唱歌|KTV|ktv"),
    ("玩桌游", "桌游|剧本杀|密室"),
    ("骑车", "骑车|骑行"),
    ("去公园", "公园"),
    ("看演出", "演出|演唱会|音乐节|livehouse|Livehouse|话剧"),
    ("自习", "自习|图书馆"),
    ("吃饭", "吃饭|吃个饭|吃顿饭|吃晚饭|晚餐|午饭|吃东西|早午餐|早晚饭|夜宵"),
]


# ---------- 时间说法 ----------
def hour_words(m):
    h, mm = divmod(m, 60)
    part = (
        "早上"
        if h < 9
        else "上午"
        if h < 12
        else "中午"
        if h < 13
        else "下午"
        if h < 18
        else "晚上"
    )
    return part + CN[(h - 1) % 12 + 1] + "点" + ("半" if mm >= 30 else "")


def day_words(d, today):
    n = (d - today).days
    if n == 0:
        return "今天"
    if n == 1 and d.weekday() < 5:
        return "明天"
    if (d.month, d.day) == (1, 1):
        return "元旦"
    wk = (
        (d - dt.timedelta(d.weekday())) - (today - dt.timedelta(today.weekday()))
    ).days // 7
    return (
        f"{d.month}月{d.day}日"
        if wk > 1
        else ("下" if wk == 1 else "") + "周" + DAYS[d.weekday()]
    )


def win_words(w, today):
    d = day_words(dt.date.fromisoformat(w["date"]), today)
    s, e = w["s"], w["e"]
    if s <= 9 * 60 and e >= 21 * 60:
        return d
    if w.get("part"):
        return d + w["part"]
    for k in ("上午", "中午", "下午", "晚上"):
        if (s, e) == (PARTS[k][0] * 60, PARTS[k][1] * 60):
            return d + k
    if e >= 22 * 60:
        return d + hour_words(s) + "以后"
    a, b = hour_words(s), hour_words(e)
    return d + a + "到" + (b[2:] if a[:2] == b[:2] else b)


def meal_part(text):
    """「今晚」「吃个晚饭」「午饭」"""
    if re.search("今晚|明晚|晚饭|晚餐|夜宵", text):
        return "晚上"
    if re.search("午饭|午餐|中饭", text):
        return "中午"
    return "早上" if re.search("早饭|早餐", text) else None


def part_said(text, s, e):
    """「中午」 when that is all they said about the hour; None when they named one"""
    if find_hours(text) != (None, None):
        return None
    for k in ("早上", "上午", "中午", "下午", "傍晚", "晚上"):
        if (s, e) == (PARTS[k][0] * 60, PARTS[k][1] * 60) and (
            k in text or k == meal_part(text)
        ):
            return k
    return None


def span(item):
    """(from, to) that an agreed or written-down thing takes, in minutes; None: only the day is known"""
    if item.get("s") is not None:
        return item["s"], item.get("e") or item["s"] + 60
    if item.get("part") in PARTS:
        return PARTS[item["part"]][0] * 60, PARTS[item["part"]][1] * 60
    return None


# ---------- 谁对谁 ----------
# 一方为另一方做的事（「你教我弹吉他」「把相机借给你」）里，我、你 是说话的人和对方。存进条子时换成两个记号，
# 给谁看就换成谁的说法，所以不会借进借出、教和学弄反。
ONE, TWO = "〔甲〕", "〔乙〕"


def directed(v):
    return bool(re.search(r"我(?!们)|你", v)) or v.startswith("帮忙")


def marked(v, me, you):
    """act 或 detail 里的我、你 → 记号；做事的人没写出来就是说话的人自己"""
    v = re.sub(r"^帮忙", "你帮我", v)
    return re.sub(r"我(?!们)", me, re.sub("你们?", you, v))


def deed(v, me, you):
    """一句完整的「谁对谁做」；一起做的事原样返回"""
    if not directed(v):
        return v
    v = re.sub(r"^帮忙", "你帮我", v)
    v = re.sub(r"^想?(?:请|让|叫)(?=你[^你]{0,14}我)", "", v)
    v = re.sub(r"^聊聊(?=[我你].)", "", v)
    if v[0] not in "我你":
        v = "我" + v
    return marked(v, me, you)


def seen(x, a, b):
    """记号 → 名字或「你」，条子里每一处都换"""
    if isinstance(x, str):
        return x.replace(ONE, a).replace(TWO, b)
    if isinstance(x, list):
        return [seen(i, a, b) for i in x]
    if isinstance(x, dict):
        return {k: seen(v, a, b) for k, v in x.items()}
    return x


def label(it, today):
    k = it["kind"]
    if k == "yes":
        return "愿意"
    if k == "want":
        return "想约"
    if k == "act":
        if it.get("tell"):
            return it["act"]
        if it["act"].startswith("帮忙"):
            return "想请TA" + it["act"]
        if it["act"].startswith("你"):
            return "想请" + it["act"]
        return "想" + it["act"] if not it["act"].startswith("想") else it["act"]
    if k == "noact":
        return ("不" if it["act"][0] in "吃喝" else "不想") + it["act"]
    if k == "detail":
        return it["text"]
    if k == "time":
        out = []
        for w in it["wins"]:
            t = win_words(w, today)
            out.append(t)
        return "、".join(out) + "可以"
    if k == "block":
        return "、".join(win_words(w, today) for w in it["wins"]) + "不行"
    if k == "until":
        return hour_words(it["until"]) + "前结束"
    if k == "last":
        return (
            "待"
            + (
                CN.get(it["mins"] // 60, str(it["mins"] // 60))
                + ("个半" if it["mins"] % 60 else "个")
                + "小时"
                if it["mins"] >= 60
                else "半小时"
                if it["mins"] == 30
                else f"{CN.get(it['mins'], it['mins'])}分钟"
            )
            + "左右"
        )
    if k == "place":
        return "在" + it["place"] + "附近"
    if k == "peace":
        return "想和好"
    if k == "via":
        return {"call": "可以打个电话", "meet": "可以当面说"}[it["via"]]
    return it["text"]


def _wins(v, today):
    out = []
    for w in v if isinstance(v, list) else []:
        d = dt.date.fromisoformat(str(w["date"]))
        s, e = int(w["s"]), int(w["e"])
        if 0 <= (d - today).days <= 21 and 0 <= s < e <= 24 * 60:
            p = w.get("part")  # 「中午」 as said, with no hour in it
            fits = p in PARTS and (s, e) == (PARTS[p][0] * 60, PARTS[p][1] * 60)
            out.append({"date": d.isoformat(), "s": s, "e": e, **({"part": p} if fits else {})})  # fmt: skip
    if not out:
        raise ValueError("时间不对")
    return out[:8]


def clean(raw, today):
    """只认得下面这些字段，别的一律丢掉；文字由程序重写。认不出来就抛错。"""
    k = raw.get("kind")
    it = {"kind": k}
    if k in ("yes", "want", "peace"):
        pass
    elif k in ("act", "noact"):
        a = re.sub(r"[^\w\u4e00-\u9fff ]", "", str(raw["act"]))[:24].strip()
        # 日子和时段另有一条，不留在活动里
        a = re.sub(
            r"^(?:想要|想|要|一起|今天|明天|后天|今晚|明晚|元旦|(?:下|这|本)?(?:周|星期|礼拜)[一二三四五六日天末]|早上|上午|中午|下午|傍晚|晚上)+(?=.{2})",
            "",
            a,
        )
        # 「帮我看简历」 is read by the other side too: who helps whom must stay clear
        a = re.sub(
            r"^(?:想?请|让|叫)?(?:你|TA|他|她)?帮(?:我|忙)(?:一?下)?(?=.{2})", "帮忙", a
        )
        a = re.sub(r"^去(?=[吃喝看玩逛打唱爬散跑做].)", "", a)
        if re.fullmatch(r"[^去逛]{0,6}(馆|公园|商场|书店)", a) and a[0] not in "看参":
            a = "去" + a
        # 「来接我」「教我弹吉他」: 做事的是对方，写出来
        if k == "act":  # 不写谁，就是说话的人自己
            a = re.sub(r"^我(?!们|的|家)(?=.{2})", "", a)
        if k == "act" and re.search(r"我(?!们|的|家)|[看听]我的", a) and "你" not in a and a[0] != "我":  # fmt: skip
            a = "你" + a
        if not a or SENSITIVE.search(a):
            raise ValueError("活动不对")
        it["act"] = a
        if k == "act" and raw.get("still") is True:  # needs no time (app.bump.sky)
            it["still"] = True
            if raw.get("tell") is True:  # a message handed over: nothing is asked
                it["tell"] = True
    elif k in ("time", "block"):
        it["wins"] = _wins(raw.get("wins"), today)
    elif k == "until":
        it["until"] = int(raw["until"])
        if not 8 * 60 <= it["until"] <= 24 * 60:
            raise ValueError
    elif k == "last":
        mins = int(raw["mins"])
        it["mins"] = mins if mins <= 20 else round(mins / 30) * 30
        if not 1 <= it["mins"] <= 600:
            raise ValueError
    elif k == "place":
        p = re.sub(r"[^\w\u4e00-\u9fff]", "", str(raw["place"]))[:10]
        p = re.sub(r"(附近|那边)$", "", p)
        if (
            len(p) < 2
            or SENSITIVE.search(p)
            or re.search(r"哪|什么|随便|都行|都可以|这里|那里|家里?$", p)
        ):
            raise ValueError
        it["place"] = p
    elif k == "via" and raw.get("via") in ("call", "meet"):
        it["via"] = raw["via"]
    elif k == "detail":
        it["text"] = re.sub(r"[\r\n]", "", str(raw.get("text", ""))).strip("，。；、 ")[
            :24
        ]
        if (
            len(it["text"]) < 2
            or SENSITIVE.search(it["text"])
            or DANGER.search(it["text"])
        ):
            raise ValueError
    elif k == "note":
        it["text"] = str(raw.get("text", ""))[:60].strip()
    else:
        raise ValueError("不认识的内容")
    if k == "note" and not it["text"]:
        raise ValueError
    it["text"] = label(it, today)
    return it


# ---------- 本地规则 ----------
def find_days(c, today):
    out = []

    def add(d):
        if d not in out:
            out.append(d)

    mon = today - dt.timedelta(days=today.weekday())
    if re.search(r"今天|今晚|今儿", c):
        add(today)
    if re.search(r"(?<!大)后天", c):
        add(today + dt.timedelta(2))
    if re.search(r"明天|明晚|明儿", c):
        add(today + dt.timedelta(1))
    if "元旦" in c:
        add(
            today
            if (today.month, today.day) == (1, 1)
            else dt.date(today.year + 1, 1, 1)
        )
    for m in re.finditer(
        r"(下下|下|这|本)?个?(?:周|星期|礼拜)([一二三四五六日天末](?:[、和或跟]?[一二三四五六日天](?![点个]))*)",
        c,
    ):
        for ch in m.group(2):
            if ch in "、和或跟":
                continue
            for x in (5, 6) if ch == "末" else ("一二三四五六日天".index(ch),):
                x = min(x, 6)
                d = mon + dt.timedelta(x)
                if m.group(1) in ("下", "下下"):
                    d += dt.timedelta(7 * len(m.group(1)))
                elif d < today:
                    if ch == "末":
                        continue
                    d += dt.timedelta(7)
                add(d)
    return out


HOUR = re.compile(
    r"(早上|上午|中午|下午|傍晚|晚上|晚)?(十[一二]?|[一二两三四五六七八九]|\d{1,2})(?:点|[:：](?=\d))(半|\d{2})?(?:钟)?(以后|之后|过后|后|以前|之前|前)?"
)


def find_hours(c):
    """返回 (开始, 结束, 是不是最晚结束)"""
    s = e = None
    for m in HOUR.finditer(c):
        h = NUM.get(m.group(2)) or (int(m.group(2)) if m.group(2).isdigit() else 0)
        if not 0 < h <= 24:
            continue
        p = m.group(1) or ""
        if h < 12 and (p in ("下午", "傍晚", "晚上", "晚") or (not p and h < 8)):
            h += 12
        t = h * 60 + (
            30
            if m.group(3) == "半"
            else int(m.group(3) or 0)
            if (m.group(3) or "0").isdigit()
            else 0
        )
        if (m.group(4) or "") in ("以前", "之前", "前"):
            e = t
        elif s is None:
            s = t
        else:
            e = t
    return s, e


_ROLE = re.compile(
    r"(?:找|缺|招|要|求)(?:一?个|一位|位|名|人)?((?:会|懂|做|擅长|熟悉)?[A-Za-z\u4e00-\u9fff]{1,10}?)(?:的(?:人|同学)?|同学|的人)?(?=一起|来|帮|，|,|。|$)"
)
_WORK = re.compile(
    r"(?:一起|来|想|在|帮我?|，|^)(?:做|搞|开发|参加|打|办)(?:一?个|的)?([A-Za-z\u4e00-\u9fff]{2,14}?)(?=，|,|。|！|的(?:人|同学)|缺|$)"
)


def team_need(text, today):
    """招人的一句话：要做什么、缺什么人"""
    out = []

    def add(it):
        try:
            out.append(clean(it, today))
        except ValueError:  # a private word in it: not carried
            pass

    w, r = _WORK.search(text), _ROLE.search(text)
    if w:
        add({"kind": "act", "act": "做" + w.group(1)})
    if r and r.group(1) not in ("人", "队友", "伙伴", "搭子"):
        role = r.group(1)
        add(
            {
                "kind": "detail",
                "text": f"缺一个{role}{'的人' if role[0] in '会懂做' else ''}",
            }
        )
    return out


_WHAT = r"([^\s，。！？,!?]{1,10}?)(?=$|用|周|下周|今天|明天|后天|今晚|明晚|，|。|吧|吗|行不行)"


def _favour(c):
    """「跟TA借相机」「让TA教我游泳」「把帐篷借给TA」 when the model did not answer:
    never let a favour shrink into 「见个面」"""
    if re.search(r"不(想|要|用|敢|好意思)(再)?(跟|向|找|让|请|把)", c):
        return ""
    if m := re.search(
        r"(?:跟|向|找|问|和)TA借(?!给|口)(?:一下|个|一?[台本把件张])?" + _WHAT, c
    ):
        return "跟你借" + m.group(1)
    if m := re.search(r"把([^，。]{1,8}?)(借|还|送)给TA", c):
        return f"把{m.group(1)}{m.group(2)}给你"
    if m := re.search(r"(?:让|请|找|叫)TA(教|陪|帮|还|送|接|借给|借)我" + _WHAT, c):
        return f"你{m.group(1)}我{m.group(2)}"
    return ""


def by_rules(text, mode, today, days_said=()):
    # days_said: 对方提过的日子，「三点以后行」说的就是那天
    take, keep, no = [], [], False

    def add(**k):
        try:
            it = clean(k, today)
            if it not in take:
                take.append(it)
        except ValueError, KeyError:
            pass

    if mode == "team":
        for it in team_need(text, today):
            add(**it)
    clauses = [
        x.strip()
        for x in re.split(
            r"[，。；！？!?;,\n~…]+|(?:但是|不过|可是|而且|然后|但(?!愿))", text
        )
        if x and x.strip()
    ]
    last = list(days_said)
    for c in clauses:
        if re.search(
            r"(去|在)?(哪里|哪儿|哪|几点|什么时候|什么地方|怎么约|干嘛|做什么)(呢|啊|见|碰|吃|玩|好|合适|比较好)*$|(吗|呢)$",
            c,
        ) and not find_days(c, today):
            continue  # 问句：没有事实可带
        used = False
        private = bool(SENSITIVE.search(c))
        if mode == "peace":
            if re.search(
                r"(不想|不要|没想|不愿意?)(跟.{0,4}|和.{0,4})?(和好|说话|理|见)|还在气|还很气|还生气|没消气",
                c,
            ):
                no = True
                keep.append(c)
                continue
            if re.search(
                r"和好|和解|道歉|对不起|不气了|不生气|消气|不想(再|继续)?(吵|冷战|闹)|别(吵|冷战)|说开|翻篇",
                c,
            ):
                add(kind="peace")
                used = True
            if re.search(r"电话|语音", c):
                add(kind="via", via="call")
                used = True
            elif re.search(r"当面|见面|见个面|见一面|出来", c):
                add(kind="via", via="meet")
                used = True
        else:
            if re.search(
                r"不想(去|见|约|出门|出来)|不太想(去|见|约)|不去了?$|没兴趣|^算了|不约|不想答应|想拒绝",
                c,
            ) and not re.search("但还是|也行", c):
                no = True
                keep.append(c)
                continue
            if not private and re.search(
                r"想约|约(她|他|TA|ta)?.{0,6}(出来|见|一?下)|想见|见一?面|出来玩", c
            ):
                add(kind="want")
                used = True
            if re.search(
                r"^(可以|好|行|OK|ok|没问题|愿意|想去|当然|好呀)(啊|呀|的|哦|吧|了)?$|^(可以|愿意|想去|没问题)",
                c,
            ):
                add(kind="yes")
                used = True
            favour = _favour(c)
            if favour and not private:
                add(kind="act", act=favour)
                used = True
            for name, pat in () if favour else ACTS:
                if re.search(pat, c):
                    if name == "吃饭" and any(
                        i["kind"] in ("act", "noact") and i["act"].startswith("吃")
                        for i in take
                    ):
                        break
                    neg = re.search(
                        r"(不想|不要|不爱|不喜欢|别|不能|不太|讨厌|不(?=[吃喝看玩逛打去])).{0,4}("
                        + pat
                        + ")",
                        c,
                    )
                    add(kind="noact" if neg else "act", act=name)
                    used = True
                    break
            if not private and re.search(
                r"太吵|安静|人少|别太贵|便宜|AA|aa制|带(个|上)?.{0,4}(朋友|同学|室友|人)|室内|近一点|别太远|不吃辣|能停车|地铁|请客|多聊|聊聊",
                c,
            ):
                add(kind="detail", text=c)
                used = True
            m = re.search(
                r"(?:在|离|去)([\u4e00-\u9fa5A-Za-z]{2,8})(?:附近|那边|见)", c
            )
            if m and not SENSITIVE.search(m.group(1)):
                add(kind="place", place=m.group(1))
                used = True
        m = re.search(r"(十[一二五]?|二十|[一二两三四五六七八九]|\d{1,2})分钟", c)
        if m and mode != "peace":
            w = m.group(1)
            n = {"十五": 15, "二十": 20}.get(w) or NUM.get(w) or int(w)
            if 1 <= n <= 60:
                add(kind="last", mins=n)
                used = True
        m = re.search(r"(半|[一二两三四五六]|\d)个?(半)?(?:小时|钟头)", c)
        if m and mode != "peace":
            add(
                kind="last",
                mins=30
                if m.group(1) == "半"
                else (NUM.get(m.group(1)) or int(m.group(1))) * 60
                + (30 if m.group(2) else 0),
            )
            used = True
        # 时间，两种情形通用
        days = find_days(c, today)
        s, e = find_hours(c)
        rest = re.sub(
            r"今天|今晚|今儿|明天|明晚|明儿|后天|元旦|(下下|下|这|本)?个?(周|星期|礼拜)[一二三四五六日天末]|[吧呢啊呀]",
            "",
            c,
        )
        if (
            days
            and s is None
            and e is None
            and len(rest) >= 2
            and not re.search(
                r"有空|可以|行|OK|ok|约|见|来|去|看|吃|喝|玩|都|方便|没空|没时间|不在|有事|有课|加班|上班|出差|考试|补觉|早上|上午|中午|下午|晚|傍晚|逛|走",
                c,
            )
        ):
            days = []  # “今天好累”不是在说有空
        part = next(
            (p for p in ("早上", "上午", "中午", "下午", "傍晚", "晚上") if p in c),
            meal_part(c),
        )
        early = re.search(
            r"别太晚|不(想|能|要)?.{0,3}太晚|早点(结束|回|走|散|睡)|早些(结束|回)|不熬夜",
            c,
        )
        if early or (
            e is not None and s is None and re.search("结束|回|走|到家|睡|散", c)
        ):
            add(kind="until", until=e if e is not None else 20 * 60)
            used = True
        elif days or ((s is not None or e is not None or part) and last):
            ds = days or last
            lo, hi = (
                (PARTS[part][0] * 60, PARTS[part][1] * 60)
                if part
                else (9 * 60, 22 * 60)
            )
            if s is not None:
                lo, hi = (
                    s,
                    (
                        e
                        if e is not None and e > s
                        else 22 * 60
                        if re.search("后", c) or not part
                        else max(hi, min(s + 180, 23 * 60))
                    ),
                )
            elif e is not None:
                hi = e
            bad = re.search(
                r"不行|没空|没时间|不方便|不在|有事|有课|加班|要上班|出差|开会|考试|补觉|不可以|不能|除了",
                c,
            )
            if not bad:  # 先说“周末”又说“周日”：以后说的、更窄的为准
                ids = {d.isoformat() for d in ds}
                take[:] = [
                    i
                    for i in take
                    if not (
                        i["kind"] == "time" and ids <= {w["date"] for w in i["wins"]}
                    )
                ]
            if lo < hi:
                add(
                    kind="block" if bad else "time",
                    wins=[
                        {"date": d.isoformat(), "s": lo, "e": hi}
                        | ({"part": part} if part and s is None and e is None else {})
                        for d in ds
                    ],
                )
            used = not (bad and re.search("有课|加班|上班|出差|开会|考试|补觉|有事", c))
            last = ds
        if (not used or private) and not re.fullmatch(
            r"(好吧|行吧|好的?|嗯+|哦+|唉+|哎+|哈+|那个?|算是|其实|就这样|谢谢)[吧啊呀呢]?",
            c,
        ):
            keep.append(c)
    return {
        "take": take,
        "keep": [{"kind": "note", "text": k[:60]} for k in keep][:8],
        "no": no,
    }
