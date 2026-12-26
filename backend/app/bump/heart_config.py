"""「偶尔问问」的全部可调项。换参数、换提示词只改这个文件；主流程在 heart.py，跨 Agent 的字段在 heart_broker.py。

两套节奏共用同一套状态和隐私规则：daily_default 平时用，event_live 用在打开了大屏的活动房间。
数值来自 Muse 12-26 的建议。改完跑 tests/agent/test_heart.py，里面有几条底线，参数怎么换都要过。"""

import re
from dataclasses import dataclass
from datetime import timedelta as T
from zoneinfo import ZoneInfo

# felix, 12-27: put away for now. Off: no button, no rounds, no cards in the chat
ENABLED = False


@dataclass(frozen=True)
class Profile:
    name: str
    # ---- 什么时候问：固定窗口，和有没有人放过心意无关 ----
    weekdays: tuple[int, ...] | None  # 0 = 周一；None = 每天
    hour: int | None  # 窗口从几点起；None = 全天按 every 循环
    every: T | None  # 每隔多久一个窗口，对齐整点
    delay: tuple[T, T]  # 窗口开始后随机推迟多久
    step: T  # 推迟的时间按多大的格子取整
    answer_for: T  # 一批开着多久。到点统一揭晓、统一关闭
    # ---- 问谁 ----
    k_min: int  # 候选里至少有几个真人才问；不够就只发房间回顾，不用假人凑
    k_max: int  # 每次从最多几个人里选
    wish_share: float  # 有心意时优先选那一对的机会；不能是 1，否则收到问题就等于知道答案
    met_weight: int  # 说好过事情的两个人，随机选中的机会是别人的几倍
    min_stay: T  # 进群多久以后才问
    # ---- 冷却 ----
    receiver_gap: T  # 同一个人两批之间
    pair_gap: T  # 同一对人两次之间
    backoff: tuple[T, ...]  # 连着几次没理，下次至少隔多久；空 = 不退避
    refuse_gap: T  # 选了「先不了」以后多久不再问这一对（「不再问 TA」是永久）
    # ---- 心意 ----
    wish_for: T  # 放下的心意保留多久
    wish_step: T  # 到期时间取整到多大的格子
    # ---- 线下活动以后（只有 daily_default 用；提醒和首轮跟进排在活动后，见 README 路线图）----
    after_event: dict[str, tuple[T, T]] | None = None


DAILY_DEFAULT = Profile(
    name="daily_default",
    weekdays=(1, 4), hour=17, every=None,
    delay=(T(hours=2), T(hours=4)), step=T(minutes=15), answer_for=T(hours=72),
    k_min=3, k_max=6, wish_share=0.5, met_weight=3, min_stay=T(days=1),
    receiver_gap=T(days=7), pair_gap=T(days=30),
    backoff=(T(days=14), T(days=30), T(days=60), T(days=120)), refuse_gap=T(days=180),
    wish_for=T(days=14), wish_step=T(days=1),
    after_event={
        "thanks": (T(0), T(0)),  # 当天只发感谢和回顾，不提问
        "first_round": (T(hours=18), T(hours=36)),
        "remind_opened_once": (T(days=5), T(days=7)),
        "expire": (T(days=10), T(days=14)),
    },
)  # fmt: skip

EVENT_LIVE = Profile(
    name="event_live",
    weekdays=None, hour=None, every=T(minutes=20),
    delay=(T(0), T(minutes=2)), step=T(seconds=30), answer_for=T(minutes=8),
    k_min=3, k_max=6, wish_share=0.5, met_weight=3, min_stay=T(minutes=3),
    receiver_gap=T(minutes=5), pair_gap=T(hours=2), backoff=(), refuse_gap=T(days=180),
    wish_for=T(hours=3), wish_step=T(minutes=20),
)  # fmt: skip

PROFILES = {p.name: p for p in (DAILY_DEFAULT, EVENT_LIVE)}
# 活动房间的阶段用哪套节奏。主持人在大屏上切换；「after」= 散场以后
PHASES = {"booth": "event_live", "show": "event_live", "after": "daily_default"}
CLOCK = ZoneInfo("Asia/Shanghai")
RECAP_GAP = T(hours=20)  # 人不够时改发的房间回顾，同一个人至少隔多久一条

# 主持人手动发一批以后，至少开多久才能揭晓
HOST_OPEN = T(seconds=45)
SKIP_HOST = False  # True = 建群的账号不参加；False = 和别人一样，自己点了「可以」才算

# ---------- 频率上限（防止挨个试探） ----------
WISH_PER_DAY = 8  # 一个人 24 小时内最多放几个心意
PAIR_PER_DAY = 6  # 一个人 24 小时内对同一个人最多动几次（放下、收回）

# ---------- 共同的背景 ----------
# 问题里只能提到这些。活动名按群码写；没写的用 EVENT_ANY
EVENTS = {"4FFB2T": "2026 π客松现场"}
EVENT_ANY = "这次活动"

# ---------- 能表达什么、能回什么 ----------
KINDS = {"keep": "散场后还想保持联系", "build": "下次一起做项目", "chat": "偶尔聊聊"}
ACTIONS = {"want": "想继续联系", "later": "以后再说", "no": "先不了", "never": "不再问 TA"}

# ---------- 对外只有四种状态，每种一句固定的话 ----------
STATES = {
    "IDLE": "",
    "WAITING": "记下了。到点一起揭晓，之前随时能改。",
    "MUTUAL_ACCEPT": "你们俩都想继续联系。",
    # 拒绝、没理、没看到、过期、收回、拉黑，全都是这一句
    "CLOSED_NO_MATCH": "这一轮结束了，没有新消息。",
}
# 每张卡下面固定的一句，对谁都一样
NOTE = "每个人都在同一时间收到一张。"
# 进群一会儿以后问一次，点了「可以」才会问 TA、才会拿 TA 去问别人
INVITE = "散场前后，到了固定的时间，我会问大家一句：还想不想和这里的某个人继续联系。两个人都想，我才告诉他们俩。也问问你吗？"
MATCH_SAY = "你和{name}都想继续联系。"

# 有人打听别人放没放过心意、选了什么：不管有没有，都是这一句
PROBE_SAY = "有没有，我对谁都不说。你想继续联系谁，可以自己放个心意。"
PROBE = re.compile(
    r"(谁|有没有人?|是不是).{0,10}(放了?.{0,3}心意|想(和|跟)?我?(继续|保持)联系我?)"
    r"|(放|给|对).{0,10}心意.{0,4}(吗|没有|了没|？|\?)"
    r"|(想不想|愿不愿意|还想)(和|跟)我(继续|保持)联系"
    r"|(心意|问问|那张卡|继续联系).{0,10}(选了什么|怎么选|选的什么|拒绝)"
)

# ---------- 在对话框里说出来 ----------
# 「散场后还想和小满保持联系」出一张确认卡；说了要问、要约的，走递句话
WISH_WORDS = re.compile(r"(保持|继续|再|常|多)联系|(以后|散场后?|之后|往后).{0,8}(联系|聊聊|来往)|下次.{0,6}一起做项目")
WISH_NOT = re.compile(r"问|约|帮我(?!记)|告诉|跟(他|她|TA)说|不想|别再|不要|不用|吗|？|\?")
WISH_SAY = "我先收着，不去问{name}。到点的时候{name}也这么想，我就告诉你们俩。"

# ---------- 怎么问 ----------
# 模型写不出合格的句子、超时、或者 USE_MODEL = False，就用 FALLBACK
USE_MODEL = True
TIMEOUT = 12  # 秒
HEAT = 0.8
MAX_LEN = 60
# 模型只拿到共同背景：对方名字、活动、房间、两个人是不是说好过一件事
SYSTEM_PROMPT = """你是 Tiro，用户的私人助手，像认识很久的朋友。活动快散场了，你按固定的时间，和房间里每个人回顾一下今天，顺口问一句以后还想不想和其中一位继续联系。

【怎么说】
- 这句话是说给用户听的，问用户以后还想不想和「对方」继续联系。「对方」是第三个人，不在场：不要叫着对方的名字说话。称呼用户一律用「你」。
- 一句话，15 到 45 个字，以问号结尾。必须写出对方的名字，只问这一个人，不问「谁」「哪位」。
- 像朋友发微信，平实，不煽情，不夸对方，不劝用户答应。不用破折号，不用「缘分」「难得」「值得」「这段」这类词。
- 只能用给你的共同背景。不编两个人聊过什么、做过什么。
- 不说也不暗示对方怎么想，不说有人问过、有人惦记、有人托你。

句子的样子（对方是林一），换个说法，别照抄：
「散场以后，还想和林一联系吗？」
「林一今天也在这个房间，你以后想不想接着和 TA 联系？」
「今天快结束了，你和林一以后还联系吗？」

只输出 JSON：{"ask":"这句话"}"""
# 每次随机给一种起头，不然句句都是「今天在……」。和有没有人放心意无关
OPENINGS = ("从散场说起", "从对方的名字说起", "从活动说起", "从房间说起", "直接问")
FALLBACK = {
    # 说好过一件事的两个人
    True: (
        "{event}这儿，你和{name}说好过一件事。散场以后，还想继续联系吗？",
        "今天你和{name}在{event}约好过一件事。以后还想接着联系吗？",
    ),
    # 只是在同一个房间
    False: (
        "{event}，你和{name}都在「{room}」里。散场以后，想和 TA 继续联系吗？",
        "今天你和{name}都来了{event}。以后还想和 TA 联系吗？",
    ),
}
RECAP = "{event}：「{room}」里今天有 {people} 个人。{met}谢谢你来。"
RECAP_MET = "你说成了 {n} 件事，都在日历和私信里。"
# 模型的句子（名字先换成 TA）碰到这些就不用：替对方表态、暗示有人来问过、催促
FORBIDDEN = re.compile(
    r"(TA|他|她|对方|人家)(也|都|很|好像|可能|应该|大概)*(说(?!好过)|想|在等|希望|喜欢|等着|盼|期待)|也想|有人|托我|惦记|心意|暗恋|喜欢你|在等你|想你|告诉我|偷偷|悄悄|错过|不如|赶紧|快去|哪位|哪个人|谁|大家"
)


def check() -> None:
    """The lines no setting may cross."""

    for p in (DAILY_DEFAULT, EVENT_LIVE):
        assert p.k_min >= 3 and 0 < p.wish_share <= 0.6, p.name
        assert p.answer_for > T(0) and p.delay[0] <= p.delay[1], p.name


check()
