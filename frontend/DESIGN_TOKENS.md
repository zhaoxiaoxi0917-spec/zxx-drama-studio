# ZX Drama Studio (`zxxdrama`) — 蓝白渐变设计规范与命名 Token 词典

> **核心视觉命题**：在 100% 保持原版流体雕塑 `ZX` SVG 徽标不变的前提下，以一套严格的**设计规范规定词（Design Keywords）**与**命名 CSS Design Tokens** 驱动全站组件，彻底杜绝零散硬编码色块与廉价模板感，呈现明亮通透、层次分明的电影制片级蓝白渐变界面。

---

## 一、五大官方设计规定词（Canonical Design Keywords）

全站所有页面、弹窗与交互卡片均围绕以下五组固定规定词构建：

| 规定词代号 | 中文规定词 | 英文规范词 | 视觉与物理质感定义 |
| :--- | :--- | :--- | :--- |
| **KW-01** | **ZX 蓝白 · 光学钴蓝渐变** | *ZX Sapphire-to-Ice Gradient* | 从深海午夜蓝 (`--zx-blue-900`) 经皇家钴蓝 (`--zx-blue-600`) 过渡至天青冰蓝 (`--zx-blue-400`) 的三段式高纯度光学渐变 |
| **KW-02** | **冰晶玻璃 · 三层冰瓷抬升** | *Glacier Crystal Glass & Ceramic Elevation* | 顶栏采用高饱和度磨砂冰晶玻璃 (`--zx-gradient-chrome`)；画布与工作片形成「柔和网格底板 → 冰瓷主面板 → 内嵌凹槽」三层物理景深 |
| **KW-03** | **柔和网格光晕 · 呼吸感画布** | *Soft Atmospheric Mesh Canvas* | 全局底板以珍珠冰白 (`--zx-white-ice`) 为基底，在左上、右上、底部四角铺设低频弥散径向蓝青光晕 (`--zx-gradient-canvas`) |
| **KW-04** | **电影工作室高级感 · 精密排版** | *Executive Film-Studio Typography* | 高对比深岩墨字 (`#0F172A`) 搭配等宽时间码/参数字 (`tabular-nums` + `--zx-font-mono`)，克制留白，信息密度高而不拥挤 |
| **KW-05** | **原版流体雕塑 ZX 恒定锚点** | *Immutable Sculptural ZX Mark* | 顶栏 `zx-symbol-mark.svg` 与应用图标 `favicon.svg` 保持原始贝塞尔折带与色阶恒定不变，作为全站品牌视觉锚点 |

---

## 二、命名 CSS Design Tokens 规范表（`src/index.css`）

所有组件禁止直接硬编码渐变色值，统一通过语义类名（`.surface-chrome`、`.studio-panel`、`.studio-card`、`.surface-recessed`、`.zx-gradient-hero`、`.btn-sapphire`、`.btn-ceramic`、`.input-ceramic`）消费以下 CSS 变量。自由调色器（`ThemeCustomizer.jsx`）实时修改根变量并联动重算全部派生渐变。

### 1. 品牌蓝色阶（`--zx-blue-*`）
| Token 名称 | 默认值（冰瓷蓝白） | 职责说明 |
| :--- | :--- | :--- |
| `--zx-blue-950` | `#06133B` | 极深海墨蓝，暗部压轴与深色高对比锚点 |
| `--zx-blue-900` | `#0A1E5E` | 主渐变起色（调色器 `accent_start` 实时映射） |
| `--zx-blue-700` | `#1749CF` | 高对比交互文字、徽章深蓝 |
| `--zx-blue-600` | `#1D4ED8` | 核心品牌钴蓝主色（调色器 `accent_mid` 实时映射） |
| `--zx-blue-500` | `#3B82F6` | 激活态描边、焦点环、进度指示 |
| `--zx-blue-400` | `#38BDF8` | 主渐变天青副色（调色器 `accent_end` 实时映射） |
| `--zx-blue-200` | `#BAE6FD` | 柔和冰蓝分割线与高光边缘 |
| `--zx-blue-100` | `#DBEAFE` | 胶囊标签浅蓝底衬 |
| `--zx-blue-50`  | `#EFF6FF` | 极浅冰蓝悬浮态背景 |

### 2. 冰瓷白色阶（`--zx-white-*`）
| Token 名称 | 默认值 | 职责说明 |
| :--- | :--- | :--- |
| `--zx-white-pure` | `#FFFFFF` | 纯白高光与输入底色 |
| `--zx-white-ice` | `#EDF5FF` | 画布蓝白底调（调色器 `bg_tint` 实时映射） |
| `--zx-white-pearl` | `#F6FAFF` | 二级冰瓷卡片底色 |
| `--zx-white-frost` | `rgba(255, 255, 255, 0.90)` | 顶栏冰晶毛玻璃半透明层 |
| `--zx-white-glass` | `rgba(255, 255, 255, 0.97)` | 悬浮面板顶层丝光白 |

### 3. 五大核心渐变 Token（`--zx-gradient-*`）
| Token 名称 | 适用语义类 | 结构定义 |
| :--- | :--- | :--- |
| `--zx-gradient-canvas` | `body` | 三点弥散径向光晕 + `--zx-grad-angle` 蓝白线性底板渐变 |
| `--zx-gradient-chrome` | `.surface-chrome` | 顶栏冰晶毛玻璃垂直微渐变（配合 `--zx-glass-blur` 模糊滤镜） |
| `--zx-gradient-hero` | `.zx-gradient-hero` | 核心工作台头部英雄卡：右上天青光晕 + 珍珠白至冰蓝斜向柔和渐变 |
| `--zx-gradient-surface` | `.studio-panel` / `.studio-card` | 悬浮制片面板：丝光纯白至 `--zx-white-ice` 165° 冰瓷微渐变 |
| `--zx-gradient-accent` | `.btn-sapphire` / `.zx-gradient-text` | 主 CTA 按钮、激活步骤号与品牌标题：`--zx-blue-900 → --zx-blue-600 → --zx-blue-400` |

### 4. 阴影、圆角、间距、字号与动效 Token
- **物理投影 (`--zx-shadow-*`)**：
  - `--zx-shadow-contact`: `0 1px 2px rgba(15, 23, 42, 0.04)`
  - `--zx-shadow-panel`: 双层接触影 + 钴蓝弥散抬升影 + 顶部 `1px` 内高光
  - `--zx-shadow-card`: 轻量卡片悬浮影
  - `--zx-shadow-accent`: 光学蓝主按钮辉光投影
- **圆角 (`--zx-radius-*`)**：
  - `--zx-radius-sm` (`8px`) · `--zx-radius-md` (`12px`) · `--zx-radius-lg` (`16px`) · `--zx-radius-xl` (`20px`) · `--zx-radius-2xl` (`24px`) · `--zx-radius-pill` (`9999px`)
- **间距 (`--zx-space-*`)**：
  - `--zx-space-1` (`4px`) · `--zx-space-2` (`8px`) · `--zx-space-3` (`12px`) · `--zx-space-4` (`16px`) · `--zx-space-5` (`20px`) · `--zx-space-6` (`24px`) · `--zx-space-8` (`32px`)
- **字号与字体栈 (`--zx-text-*` / `--zx-font-*`)**：
  - `--zx-text-2xs` (`10px`) · `--zx-text-xs` (`12px`) · `--zx-text-sm` (`14px`) · `--zx-text-base` (`16px`) · `--zx-text-lg` (`18px`)
  - `--zx-font-sans`（SF Pro / Inter / PingFang SC） · `--zx-font-mono`（SF Mono / JetBrains Mono / Menlo）
- **动效曲线与时长 (`--zx-duration-*` / `--zx-ease-*`)**：
  - `--zx-duration-fast` (`120ms`) · `--zx-duration-normal` (`180ms`) · `--zx-duration-slow` (`280ms`)
  - `--zx-ease-out`: `cubic-bezier(0.16, 1, 0.3, 1)`

---

## 三、实时自由调色映射机制

当用户在顶栏打开「蓝白调色 (`ThemeCustomizer.jsx`)」调节取色器、角度、浓度滑块或预设主题时，`applyUiThemeToDom(theme)` 仅修改根级 Token：
1. `--zx-blue-900` ← `theme.accent_start`
2. `--zx-blue-600` ← `theme.accent_mid`
3. `--zx-blue-400` ← `theme.accent_end`
4. `--zx-white-ice` ← `theme.bg_tint`
5. `--zx-grad-angle` ← `${theme.gradient_angle}deg`
6. `--zx-grad-pct` / `--zx-grad-soft-pct` ← 由 `theme.gradient_strength` (`0%–100%`) 动态换算
7. `--zx-glass-blur` ← `${theme.glass_blur}px`

所有消费 `--zx-gradient-hero`、`--zx-gradient-surface`、`--zx-gradient-accent` 的组件无需重绘 DOM 即可零延迟联动响应，并支持持久化至 `localStorage` 与当前登录账号资料。
