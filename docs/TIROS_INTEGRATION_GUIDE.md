# Tiros V9 前端壳层抽离与融合边界清单

> **核心原则**：**只融合 UI 设计系统与视觉原语，不融合业务代码、不融合账号/后端体系**。  
> 原因有二：
> 1. **赛制合规**：2026 π客松禁止直接提交既有项目；独立仓 + 纯 UI 壳抽离最干净，且不暴露任何原项目业务或数据。
> 2. **48 小时效率最大化**：直接拿走 Tiros V9 已经打磨成熟的纸白美学、液态玻璃动效与 `AgentBot`/`Orb`，把 100% 算力花在《留白 / Unsaid》的新玩法和 AI 体验上，同时彻底杜绝 AI 生成前端的廉价感。

---

## 一、融合程度总览（红绿灯边界）

| 层级 | 是否复用 Tiros V9 | 具体说明 |
| :--- | :---: | :--- |
| **设计 Token 与纸白视觉规范** | ✅ 100% 复用 | `#F7F7F5` 纸白底、`carmine` 胭脂强调色、`tiros.css` 发丝分割线、排版字体 |
| **手机/桌面双端容器（`surface.tsx`）** | ✅ 100% 复用 | 桌面自动居中渲染 `402×874` 手机框（大屏路演绝佳），手机扫码打开自动全屏 |
| **Glisse 液态玻璃 + 弹簧动效** | ✅ 100% 复用 | 底部滑动玻璃 Tab 栏、`Sheet` / `Dialog` / `Toast` / `Seg` 分段控件 |
| **`AgentBot` / `Orb` 柔和角色原语** | ✅ 100% 复用 | 直接承接温房陪伴小体、呼吸等待光球、派对玩家头像、A2A 双小体贴近融合 |
| **路由骨架（`nav.tsx` / `tabbar.tsx`）** | 🟡 轻度改造 | 将原 4 Tab (`tiros/feed/msgs/contacts`) 改为 3 Tab (`home/play/archive`) |
| **用户系统 & 认证（`auth/`）** | ❌ 彻底不复用 | 黑客松场景必须**免登录 / 扫码即进**，改用轻量化 `localStorage` 匿名身份 + 10 秒选小体 |
| **Tiros 业务屏幕（`screens/`）** | ❌ 彻底不复用 | 不搬任何广场帖子、供需卡片、通讯录、群聊、设置页 |
| **Tiros 后端与 API SDK（`api/`）** | ❌ 彻底不复用 | 全部接入 `Unsaid` 全新轻量 Node.js + WebSocket 后端 |

---

## 二、精确文件抽离白名单（源路径：`Tiros/repo/frontend/src/tiros/`）

在抽离到 `Unsaid/frontend/src/shell/` 时，**仅复制以下文件**：

### 1. 样式与字体底座
- `styles/glisse-base.css`
- `styles/tiros.css`（保持原样，确保纸白、圆角、阴影、发丝线与安全区变量不变）
- `styles/app.css`（按需精简，删除 Tiros 业务页面专用规则）
- `styles/fonts.css` 及 `styles/fonts/*.woff2`

### 2. 纯 UI 壳层与物理动效
- `core/surface.tsx`（桌面 402×874 手机壳 + 移动端全屏容器）
- `core/themes.ts` & `core/theme.ts`（将默认 accent 锁定为内置 `carmine` 胭脂色）
- `core/prefs.ts`（精简为仅保留本地 `theme` / `accent` / `motion` 默认值，去除 Tiros 账号依赖）
- `core/motion.ts`、`core/glass.ts`、`core/icons.tsx`、`core/util.ts`
- `core/nav.tsx`（将 `Tab` 枚举改为 `"home" | "play" | "archive"`）
- `core/tabbar.tsx`（改为 3 个根 Tab：温房 / 同频 / 看见，保留液态玻璃滑动透镜）
- `core/kit.tsx`（复用 `RootHdr`、`NavBar`、`Seg`、`PillBtn`、`Circle`、`Blank`、`Loading`、`Composer` 等纯 UI 控件）
- `core/layers.tsx`（复用 `openSheet`/`Sheet`、`Modal`、`confirmDialog`、`toast` 等弹层）

### 3. 柔和可视化核心组件（替代 Dustbunny 小兔 & 观己光球）
- `core/bot.tsx`（`AgentBot`、`AgentAv`、`Orb`、`BOT_*` 外观选项）
- `core/botpic.tsx`、`core/botpic.css`
- `assets/bot/*.webp`（眨眼/睁眼柔和贴图）
- `vendor/glisse.js`、`vendor/glisse-spring.js`、`vendor/tirosbot.js` 及对应 `.d.ts`

---

## 三、抽离验收检查点（WS1 完成标准）

1. 全局搜索 `frontend/src/` 不存在任何 `tiros` 业务 API 路径（`/rooms/`、`/content/`、`/auth/`）或 `@/client` 引用。
2. `npm run build` 和 `tsc --noEmit` 零报错。
3. 桌面打开 `http://localhost:5173` 显示居中的 `402×874` 胭脂色纸白手机框；Chrome DevTools 切到手机视图自动全屏无白边。
4. 底部 3 个 Tab（温房 / 同频 / 看见）可平滑切换，液态玻璃滑块物理弹簧动画正常；页面内能正常渲染不同外观的 `<AgentBot />` 与 `<Orb />`。
