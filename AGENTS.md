# AGENTS.md — 《留白 / Unsaid》多 Agent 协作执行手册

> 本仓库为 **2026 π客松（48 小时黑客松）** 参赛项目。任何接入本仓库的 Agent（Claude / Gemini / Codex / Cursor）在写第一行代码前，**必须完整阅读本文档、`docs/DESIGN_SPEC.md` 和 `docs/TIROS_INTEGRATION_GUIDE.md`**。

---

## 1. 五条绝对红线（违反即返工）

1. **禁止自创 UI 视觉风格（零 AI 味铁律）**：
   - 前端**必须 100% 复用 Tiros V9 纯 UI 壳层**（纸白 `#F7F7F5`、胭脂色 `carmine` `#BE395E`、发丝分割线、Glisse 液态玻璃、`AgentBot`、`Orb`、`NavBar`/`RootHdr`/`Seg`/`Sheet`/`Toast`）。
   - **禁止**引入 Tailwind / shadcn / 紫色渐变 / 棕褐磨砂卡 / 发光霓虹按钮 / ChatGPT 气泡长对话流。
2. **AI 文本极简铁律**：
   - 任何界面中，AI 单次直接展示给用户的中文回应严格 **≤ 25 字**（温房轻回应建议 **≤ 18 字**，A2A 共鸣碎片 **≤ 20 字**）。
   - 禁止展示大段说教、心理分析报告或长篇 A2A 聊天记录。
3. **合规与边界铁律**：
   - 本仓库是**全新独立开源项目**，**绝对禁止**从 Tiros 仓库搬运 `api/`、`auth/`、`screens/`、`compliance/`、数据库 schema、后端代码或任何密钥/账号信息。
   - **禁止修改**本机 Tiros 原仓库中的任何文件，只做只读抽离。
4. **路演 0 翻车铁律**：
   - 所有依赖外部生图 / LLM 的关键路径（尤其是「4 格平行宇宙漫画」与「A2A 柔光试探」），**必须内置高质感离线/Mock 兜底样本与超时降级策略**，保证无 Key 或网络抖动时仍可完整跑通 Demo。
5. **移动端优先 + 桌面端手机框双适配**：
   - 依赖 Tiros `surface.tsx` 机制：桌面浏览器自动居中渲染 `402×874` 精致手机框（适合大屏投屏路演），手机扫码打开自动全屏适配（适合评委现场参与）。

---

## 2. 最小闭环验收标准（MVP DoD）

在开始做锦上添花功能前，必须先打通以下**最小闭环（Vertical Slice）**：

1. **P0 · UI 壳层跑通**：
   - `frontend/` 启动后能渲染 3 个底部液态玻璃 Tab：`温房（home）`、`同频（play）`、`看见（archive）`，默认 `carmine` 胭脂主题，桌面手机框 + 手机全屏均无滚动错位。
2. **P0 · 温房个人闭环（Tab 1）**：
   - 展示用户的 `AgentBot` 与带亮度层级的温房画布。
   - 支持 **文字 / HTML5 Canvas 涂鸦 / 上传照片** 三种轻输入。
   - 提交后 `Orb` 呼吸过渡 → 生成带色泽的「心念光籽」落入温房 + 展示 1 句 ≤18 字柔和回应 + 温房亮度/生长度 +1。
   - 点击光籽 → 底部 Sheet 滑抽 3 张「爱意视角牌」→ 选中 1 张一键生成 **2×2 四格「平行宇宙漫画」**（支持真实 API + 离线兜底样本）并自动写入「看见」。
3. **P0 · 扫码「真话盲盒」+ 双向心跳灯（Tab 2 模式 A）**：
   - 创建房间生成可扫码二维码 URL（免登录，扫码 10 秒选昵称 + `AgentBot` 外观即入房）。
   - 支持 2–6 人 WebSocket 实时同步：选命题 → 真人提交匿名一句（或涂鸦）→ 后端并发让每个玩家的 AI 分身仿写 1 句混入池子 → 漂浮光团投票猜「真人 vs AI」→ 揭晓答案。
   - 被认出的真人真心话带动画/状态沉淀回该玩家的温房。
   - 局末暗格「双向心跳灯」：每人可秘密轻点房间内 1 人的 `AgentBot`；仅当双方互点时，双方屏幕上的两只 `AgentBot` 贴近并亮起胭脂暖光，单向永远静默。
4. **P1 · A2A 柔光试探 + 图灵盲聊（Tab 2 模式 B）**：
   - 内置 8–10 个高质感预设灵魂人格（保证单人评委随时可体验）。
   - 后台完成 3 轮 A2A 微对话，前端**不展示长聊天记录**，仅展示两只 `AgentBot` 缓慢靠近 + 光晕融合 + 1 句 ≤20 字共鸣碎片。
   - 点击「想认出你」进入 3 轮「真人 + AI 混合盲聊」→ 指认哪句是真人 → 认出后解锁并生成「初遇漫画」卡片写入「看见」。
5. **P1 · 看见纪念册（Tab 3）**：
   - 按时间线/日历网格展示：温房演化状态、手绘涂鸦、平行宇宙漫画墙、被认出的真心话卡片。
   - 支持一键导出单张高清分享图（Canvas/html-to-image）。

---

## 3. 推荐多 Agent 并行分工

| Workstream | 负责范围 | 产出目录 |
| :--- | :--- | :--- |
| **WS1 · 前端壳层与视觉底座** | 抽离 Tiros V9 纯 UI 壳、改造 3 Tab、`carmine` 默认主题、温房视觉演化与动画组件 | `frontend/src/shell/`、`frontend/src/styles/` |
| **WS2 · Tab 1 温房 + Tab 3 看见** | 涂鸦板 Canvas、光籽落入动效、视角牌 Sheet、四格漫画卡片、纪念册与分享图导出 | `frontend/src/screens/home/`、`frontend/src/screens/archive/` |
| **WS3 · Tab 2 同频（派对 + A2A）** | 二维码建房/扫码入房、实时投票漂浮光团、双向心跳灯动效、A2A 柔光相遇、3 轮盲聊 | `frontend/src/screens/play/` |
| **WS4 · 后端状态机与 AI 接口** | Express/Fastify + WebSocket 房间状态机、内存/SQLite 持久化、3 个 AI 接口 + Prompt + Mock 兜底 | `backend/` |

---

## 4. 前后端接口最小契约（先定死，便于并行）

- `POST /api/catch`：输入 `{ text?, doodleDataUrl?, photoDataUrl?, botProfile }` → 返回 `{ id, moodColor, plantType, shortReply (<=18字), perspectives: [{ id, title, lens, promptHint } x3] }`
- `POST /api/comic`：输入 `{ catchId, perspectiveId, text?, doodleDataUrl? }` → 返回 `{ comicId, title, panels: [{ caption (<=14字), visualPrompt } x4], imageUrl, fallbackUsed }`
- `WS /ws/room/:roomId`（真话盲盒实时事件）：`room:join` / `room:state` / `round:start` / `round:submit` / `round:vote` / `round:reveal` / `heartbeat:tap` / `heartbeat:mutual`
- `POST /api/a2a/explore` & `POST /api/a2a/blind-chat`：返回 `{ partnerBot, auraColors, resonanceLine (<=20字), sessionId }` 与 3 轮盲聊消息及辨真结果。

---

## 5. Git 协作规范

- 主分支 `main` 始终保持可构建、可运行。
- 并行 Agent 建议在独立分支开发（如 `feat/ui-shell`、`feat/home-comic`、`feat/play-room`、`feat/backend-ai`），单次合并前先跑 `npm run build` / `tsc --noEmit` 验证。
- 严禁提交 `.env`、真实 API Key 或大体积临时文件。
