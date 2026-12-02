# 网页版液态玻璃（Liquid Glass）实现技能包

一套给 **AI 助手 / 开发者** 用的可复用技能包（Skill Pack）：在**网页**上实现 Apple 风格的「液态玻璃」效果——**边缘折射 + 内发光 + 轻度模糊**的玻璃质感按钮、卡片、FAB、面板。WebGL 真折射为主，另附普通 DOM 元素的 CSS/SVG 降级方案。

> 它是 [android-liquid-glass-skill](https://github.com/Tiontec/android-liquid-glass-skill)（安卓 GLES 版）的**网页平台移植**，核心算法同源：SDF 折射 + `circleMap(t) = 1 - sqrt(1 - t²)` 圆形滚降 + fill/face/rim 材质分层。

## 这是什么 / 不是什么

- ✅ 是：一份**结构化的实现规范**（`SKILL.md` + 3 篇参考 + 单文件可运行演示 + 数学验证脚本），AI 读完就能写出可用的网页液态玻璃；人也可以直接当文档读。
- ✅ 附带一个**双击就能跑的演示页**（`demo/liquid-glass-web-demo.html`，file:// 协议可用，手机上也流畅）。
- ❌ 不是：开箱即用的组件库 / npm 包。

## 文件结构

| 文件 | 给谁读 | 内容 |
|---|---|---|
| `SKILL.md` | **AI 入口，必读** | 决策表、渲染管线一页图、参数速查、验收自检 |
| `references/webgl-pipeline.md` | AI | 网页特有管线：背景纹理三来源、Y 轴对齐、DPR、premultipliedAlpha、clamp |
| `references/webgl-shaders.md` | AI | 完整 WebGL1 shader（与 Android GLES 2.0 同源）、WebGL2 迁移、圆弧胶囊变体、JS uniform 清单 |
| `references/css-approximations.md` | AI | DOM 元素降级：backdrop-filter 配方、SVG feDisplacementMap 伪折射（仅 Chromium）、能力对照 |
| `demo/liquid-glass-web-demo.html` | 人（可选） | 单文件可运行演示：拖拽玻璃 + 参数滑杆，双击即开（file:// 可用） |
| `tools/verify-cpu.py` | AI / 人 | 无浏览器复核 shader 数学的 CPU 渲染脚本（numpy + PIL） |

## 使用方法

### 方式一：给支持 Skills 的 AI 助手用（推荐）

把整个 `liquid-glass-web-skill/` 目录放进工具的技能目录：

| 工具 | 放置位置 |
|---|---|
| Minis（本技能的原始格式） | `/var/minis/skills/liquid-glass-web-skill/` |
| Claude Code | `~/.claude/skills/liquid-glass-web-skill/` |
| DSH | `~/.dsh/skills/` 解压即用 |
| 其他支持 SKILL.md 的 agent | 参照该工具的 skills 目录约定 |

放好后，AI 在遇到相关任务时会自动加载；也可以直接说一句：

> 读一下 liquid-glass-web 这个技能，然后照它做。

### 方式二：任意 AI 对话直接投喂

把 `SKILL.md` 和 `references/` 里的文件作为附件发给 AI，附一句：

> 这些是网页版液态玻璃的规范，先读完 SKILL.md，再按「快速决策」表选方案，然后完成我下面的任务。

### 方式三：人当文档读 / 先玩演示

1. 双击打开 `demo/liquid-glass-web-demo.html`，拖一拖玻璃、调一调参数，建立直觉。
2. 从 `SKILL.md` 开始（快速决策表 → 管线一页图 → 参数速查），需要公式和代码时再进 `references/*.md`。

## 任务示例（直接这样说）

- 「给网页做一个液态玻璃按钮，WebGL 真折射，参数可调。」
- 「我这个页面全是普通 DOM，给卡片加一个尽量像液态玻璃的效果（CSS 方案）。」
- 「玻璃边缘把背景掰弯了，但中心也弯了，帮我查管线哪一步错了。」
- 「把 WebGL1 的 shader 迁到 WebGL2，写成 GLSL ES 3.00。」

## 核心结论（TL;DR，与安卓版一致）

- **折射发生在玻璃边缘**：`t = 1 - (-sd)/refractionHeight`，边缘处折射最强；离边缘超过 `refractionHeight` 的内部完全透（identity 带）。
- **`circleMap(t) = 1 - sqrt(1 - t²)`** 是 1/4 圆弧滚降——Apple 玻璃"柔和弧面卷曲"的来源。
- **材质合成顺序固定**：`fill 透亮混合 → face 颜色矩阵 → rim 边缘光（单独叠加）`，颠倒会得到错误的明暗。
- **rim 上下不对称**：顶部亮、底部弱。rim 的 `topBias` 按 **y 轴向上**写的——网页 `gl_FragCoord` 恰好就是 y-up，直接用；在 y 向下坐标系里抄会得到"底亮顶暗"。
- **网页三个新问题**：背景内容要自己造成纹理（2D canvas / FBO）；三套坐标系必须对齐；够不着 WebGL 的 DOM 用 CSS 降级。

## 验证记录（v1.0.0）

`python3 tools/verify-cpu.py`（numpy 逐像素复刻同一套公式，560×340 合成场景）：

1. NaN 像素数 = 0
2. 中心 identity 带最大偏差 = 0.0（带内 8673 像素逐像素一致）
3. 折射位移公式抽查：u=2/6/12/20px 处 `out(y) == scene(y - d(u))` 偏差全部 0，且 d(2px)=22.81 与 circleMap 理论值一致；u=40（带外）恒等
4. 横亮线在玻璃内视觉位移 +6.2px、玻璃外 0（边缘掰弯、中心笔直）
5. rim 上边亮度 0.650 > 下边 0.612（顶部亮、底部弱）
6. 玻璃内发生折射的像素占比 58.6%

未验证：真实浏览器 WebGL 运行（打包环境无图形界面）。shader 为 GLSL ES 1.00 标准语法、demo JS 已过 `node --check`；首次在浏览器打开若报 shader 编译错误，把 log 发给 AI 即可定位。

## 来源与授权

- 算法源头：`liquid-glass` 2.3.0 技能包（逆向自真实上架的 Android 手表客户端 HiWear For Watch 的 `GlassEglManager` / shader，中英注释已整理成规范）；本包为其网页移植与网页管线整理。
- 本仓库输出的是**参考实现**。请只复现算法本身，不要照抄任何闭源 App 的资源、图形或商标；用于自己的产品时请自行做性能与兼容性评估。
