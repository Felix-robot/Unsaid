/* 帮助: the few things people really ask, each answered in two or three lines, all on one screen. Every answer
   describes what this build does; change them together with the behaviour. */
import { CONTACT } from "../../auth/legal"
import type { PublicConfig } from "./accountApi"

/** an answer: paragraphs split on \n; some depend on what the server has switched on */
export type Body = string | ((cfg: PublicConfig | null) => string)

export const HELP: [id: string, q: string, a: Body][] = [
  [
    "ask",
    "怎么让 Tiro 替我去问",
    "直接跟它说想找谁、什么事。它只把这件事带给对方的 Tiro，由那边换成对方听着舒服的说法。\n默认会说是你。不想说，就跟它说「先别说是我」，对方答应了才知道是谁。\n没成的话，你只会看到「这次没成」，对方也不用解释。",
  ],
  [
    "private",
    "我跟 Tiro 说的话谁能看到",
    "只有你。要约谁、问谁，它会先告诉你要带去的是什么事，你点「去问」才去；你的原话留在你这儿。\n它记住了什么，在「我的 Tiro › 记忆」里能看、能改、能删。",
  ],
  [
    "people",
    "怎么加群、认识人",
    "「消息」右上角的加号里可以扫码或输入邀请码进群。\n在群里点一个人的头像，关注之后就能私信。",
  ],
  [
    "hide",
    "不想被别人找到",
    "「设置 › 隐私」里可以把主页设成仅自己可见、不许别人搜到你，或者不让 Tiro 向别人提起你。",
  ],
  [
    "password",
    "忘记密码怎么办",
    (cfg) =>
      cfg?.emails_enabled
        ? "在登录页点「忘记密码」，按邮件里的链接重新设。\n还登录着的话，在「设置 › 账号与安全」里直接改。"
        : `用注册邮箱写信到 ${CONTACT}，我们核实后帮你重置。\n还登录着的话，在「设置 › 账号与安全」里直接改。`,
  ],
  [
    "report",
    "被打扰了，怎么举报或屏蔽",
    `对方主页右上角可以屏蔽，长按消息可以举报，我们 3 个工作日内处理。\n别的问题写信到 ${CONTACT}。`,
  ],
  [
    "delete",
    "怎么注销账号",
    "在「设置 › 账号与安全」最下面。资料和记忆马上清除，其余个人信息 15 天内删掉，不能恢复。",
  ],
]

export const bodyText = (b: Body, cfg: PublicConfig | null) =>
  typeof b === "function" ? b(cfg) : b
