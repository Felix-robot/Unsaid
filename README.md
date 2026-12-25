# 留白 / Unsaid

> **在 AI 一秒能写一万句“我爱你”的时代，只有人类会因为真正在乎而说不出口。**  
> 我们用 AI 藏起说不出口的羞怯，帮你把真正属于人的那一点心动，认出来、画出来、种成看得见的光。

**2026 π客松（微派极限创意开发挑战赛）参赛项目** · 主题：**「我爱你」**

---

## 一、产品定位与设计铁律

- **不是聊天机器人**：全站禁止 ChatGPT 式长文本对话瀑布流，**单次 AI 展示文本严格 ≤ 25 字**。
- **情绪外化 + 柔和可视化**：借鉴 *Dustbunny（Emotions to Plants）* 的柔和空间演化理念，把模糊的心动与羞怯外化为可触摸的光籽、角色状态与逐渐变暖亮的温房。
- **多模态轻表达 + 平行宇宙漫画**：借鉴 *《观己 / ANGLES》* 的核心交互（文字/涂鸦/照片输入 → 抽一张视角牌 → 生成 4 格平行宇宙漫画 → 沉淀为可视化记忆轨迹）。
- **人机混战社交辨真**：融合 A2A 灵魂替身柔光试探与 2–6 人扫码聚会「真话盲盒」+ 零尴尬「双向心跳灯」。
- **视觉壳层复用**：基于 Tiros V9 极简纸白（`#F7F7F5`）+ 胭脂色（`carmine` `#BE395E`）+ Glisse 液态玻璃与 `AgentBot` / `Orb` 纯 UI 组件库构建，彻底去“AI 味”。

---

## 二、核心 3-Tab 最小闭环

| Tab | 模块 | 最小闭环体验 |
| :--- | :--- | :--- |
| **1. 温房（心动）** | 个人日常（爱自己 & 说不出口的爱） | 写一句 / 涂鸦一笔 / 传一张图 → `Orb` 呼吸凝成「心念光籽」落入温房（≤18 字轻回应，房间变暖亮）→ 点光籽抽「爱意视角牌」→ 一键生成 4 格「平行宇宙漫画」 |
| **2. 同频（猜真话）** | 社交玩法 & 现场 Demo 核心 | **模式 A（真话盲盒）**：扫码入房 → 匿名写真心话/甩涂鸦，AI 仿写混入 → 全员点击漂浮光团猜真人/AI → 被认出的真心话发光飞回温房；局末可秘密点「双向心跳灯」。<br>**模式 B（柔光试探）**：`AgentBot` 后台 3 轮微对话 → 只展示双小体靠近 + 光晕融合 + 1 句共鸣碎片 → 双向点亮进 3 轮人机混合盲聊 → 认出真人解锁初遇漫画。 |
| **3. 看见（纪念册）** | 长期沉淀 & 裂变分享 | 极简纸卡手账，按时间陈列温房亮度演化、手绘涂鸦、平行宇宙漫画墙、被认出的真心话卡片，支持一键导出高清分享图。 |

---

## 三、文档导航（供协作者与 Coding Agent 阅读）

- [AGENTS.md](./AGENTS.md) — **所有 Coding Agent 开工必读**：硬约束、并行分工、验收标准与开发红线
- [docs/DESIGN_SPEC.md](./docs/DESIGN_SPEC.md) — **完整设计原稿**：竞品拆解、融合方案、3-Tab 详情、3 分钟路演剧本、40 小时里程碑与接口契约
- [docs/TIROS_INTEGRATION_GUIDE.md](./docs/TIROS_INTEGRATION_GUIDE.md) — **Tiros V9 前端壳层抽离与融合边界清单**

---

## 四、计划目录结构

```text
Unsaid/
├── AGENTS.md                        # Agent 协作与工程红线
├── README.md
├── .env.example                     # LLM 与生图 API 配置模板
├── docs/
│   ├── DESIGN_SPEC.md               # 完整产品设计原稿
│   └── TIROS_INTEGRATION_GUIDE.md   # Tiros V9 UI 壳抽离清单
├── frontend/                        # Vite + React + TS（Tiros V9 纯 UI 壳 + Canvas 涂鸦 + QR）
└── backend/                         # Node.js (Express/Fastify + WebSocket) + 3 个 AI 接口
```

---

## 五、快速开始（骨架搭建完成后更新）

```bash
cp .env.example .env
# 填入 LLM 与文生图 API Key

# 启动后端
cd backend && npm install && npm run dev

# 启动前端
cd frontend && npm install && npm run dev
```

---

## 六、开源与组件致谢

- UI 设计壳层与物理弹簧/液态玻璃原语抽离自团队自研开源前端壳层 **Tiros V9**（仅复用纯视觉样式、导航壳、Glisse 玻璃与 `AgentBot` 渲染原语，不含任何旧项目业务代码与后端）。
- 创意与交互灵感致谢：*Dustbunny (Emotions to Plants)*、*观己 / ANGLES*。
