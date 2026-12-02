---
name: liquid-glass-web
description: 实现「液态玻璃 / Liquid Glass」网页版视觉效果。与 liquid-glass 2.3.0 技能包（Android GLES 版）同一套核心算法：SDF 折射 + circleMap 圆形滚降 + 材质分层(face/fill/rim)，落地到 WebGL；另附 DOM/CSS 降级方案（backdrop-filter、SVG 位移贴图）与可运行的单文件演示。Use when the user wants a liquid-glass / frosted-glass / Apple-glass button, card, FAB or panel on a web page (WebGL / Canvas / CSS).
whenToUse: The user wants "liquid glass", "frosted glass", or "Apple glass" UI on the web — real SDF refraction via WebGL, or CSS/SVG approximations for plain DOM elements.
---

# 液态玻璃 · 网页版（WebGL / CSS）

网页版液态玻璃技能。核心算法与 `liquid-glass` 2.3.0（Android GLES 版）**同源**：SDF 找"离边缘多近" → `circleMap` 把"近的程度"变成"偏移量" → 沿 SDF 梯度把背后内容拉进玻璃边缘。本技能解决**网页平台的三个新问题**：

1. **"背后内容"从哪来**——浏览器里没有 `GLUtils.texImage2D(bitmap)` 那种现成镜像，要自己造背景纹理（见 `references/webgl-pipeline.md`）。
2. **坐标系统不一样**——`gl_FragCoord` 是 y 轴向上、CSS/pointer 是 y 轴向下、2D canvas 行序自顶向下，三者必须对齐。
3. **DOM 元素怎么办**——不能上 WebGL 的普通 DOM 界面，用 CSS `backdrop-filter` / SVG 位移贴图做近似（见 `references/css-approximations.md`）。

## 快速决策

| 场景 | 方案 | 参考文件 |
|---|---|---|
| 网页里有整块可自绘的区域（canvas 全屏、游戏、可视化大屏） | **WebGL 真折射**（推荐，效果与 Android 版一致） | `webgl-pipeline.md` + `webgl-shaders.md` |
| 普通 DOM 界面（按钮/卡片是 HTML 元素） | CSS `backdrop-filter` 毛玻璃 + 顶部高光/边框渐变模拟 | `css-approximations.md` |
| DOM 界面想要"伪折射" | SVG `feDisplacementMap` 位移贴图（**仅 Chromium**，诚实标注兼容性） | `css-approximations.md` |
| 只要"模糊不折射" | 折射量=0 的纯 backdrop blur（毛玻璃是液态玻璃的退化档） | `css-approximations.md` |

## 渲染管线（一页图）

```
背景内容（三选一）
  A. 离屏 2D canvas（渐变/文字/棋盘/亮线）── texImage2D ──┐
  B. WebGL 先渲到 FBO，把 FBO 当背景纹理 ──────────────────┤
  C. DOM 内容 ── 无法直接采样 → 改走 CSS 方案 ─────────────┘
                                                          ▼
                              合成 pass（全屏 quad，单次 draw）
        对每个玻璃形状：SDF → circleMap 折射采样 → fill 混合 → face 颜色矩阵 → rim 边缘光
                                                          ▼
                                              gl_FragColor 输出到屏幕
```

演示（`demo/liquid-glass-web-demo.html`）用的是 **A + 合成**：静态 2D canvas 一次上传，之后每帧只跑一个全屏 shader，手机上也流畅。

## 核心结论（TL;DR，与 Android 版一致）

- **折射发生在玻璃边缘**：`t = 1 - (-sd)/refractionHeight`，边缘处 t=1、`circleMap(1)=1` 折射最强；离边缘超过 `refractionHeight` 的内部完全透（identity）。
- **`circleMap(t) = 1 - sqrt(1 - t²)`** 是 1/4 圆弧滚降，偏移量沿径向呈弧线分布——Apple 玻璃"柔和弧面卷曲"的来源。
- **材质合成顺序固定**：`fill 透亮混合 → face 颜色矩阵 → rim 边缘光（单独叠加）`，颠倒会得到错误的明暗。
- **rim 上下不对称**：顶部亮、底部弱（环境光从上方来）。注意 rim 的 `topBias` 公式按 **y 轴向上** 的坐标写的——网页里 `gl_FragCoord` 恰好就是 y 轴向上，直接用；若你在 y 向下坐标系里抄，会得到"底亮顶暗"的反效果。

## 网页版参数速查（像素单位 = CSS px × devicePixelRatio）

| 参数 | 含义 | 典型值（CSS px） |
|---|---|---|
| `refractionHeight` | 折射带宽度 | 20~30（演示默认 24） |
| `refractionAmount` | 折射位移强度 | 30~40（演示默认 38） |
| `depthEffect` | 深度项（凸/凹立体感） | 0.2~0.5（演示默认 0.25） |
| `rimStrength` | 边缘光强度 0~1 | 0.5 左右 |
| `radius` | 圆角半径（会被夹到 min(w,h)/2） | ~0.24×min(w,h) |
| fill 权重 `D,L,N` | darken/lighten/normal | 0.15, 0.15, 0.45 |
| face `(black,white,sat,fillAlpha)` | 黑位/白位/饱和度/白填充 | 0, 1, 1.05, 0.18 |

## 必读参考（按顺序）

1. [`references/webgl-pipeline.md`](references/webgl-pipeline.md) —— 网页特有的管线：背景纹理三来源、Y 轴对齐、DPR、premultipliedAlpha、clamp。**先读这个**。
2. [`references/webgl-shaders.md`](references/webgl-shaders.md) —— 完整 WebGL1 shader（与 Android GLES 2.0 同源）+ WebGL2 迁移 + 圆弧胶囊变体 + JS 赋值清单。
3. [`references/css-approximations.md`](references/css-approximations.md) —— DOM 元素的 CSS / SVG 降级方案与能力对照。

工具：[`tools/verify-cpu.py`](tools/verify-cpu.py) —— 不开浏览器即可复核 shader 数学的 CPU 渲染脚本（v1.0.0 六项检查全过，结果见包内 README）。

## 验收自检（网页特有项加粗）

- [ ] 玻璃边缘能把背景"掰弯"：放一条穿过玻璃的亮线，线在边缘应明显弯曲，**玻璃中心处线保持笔直（identity 带）**。
- [ ] 边缘有一圈**顶部亮、底部弱**的内发光（不是均匀描边）。
- [ ] 无上下颠倒（**检查 `UNPACK_FLIP_Y_WEBGL` 与 `gl_FragCoord` 的 y-up 约定是否一致**）。
- [ ] 无右侧/下侧暗边、边缘无拉丝（clamp + 半像素采样生效）。
- [ ] **高 DPR 屏（×3）上玻璃不糊、参数观感与 ×1 一致（所有 px 参数乘了 dpr）**。
- [ ] 拖动玻璃，折射实时更新（pointer 事件的 y 换算：`glY = (cssH - clientY) × dpr`）。
- [ ] **页面滚动/缩放后玻璃仍然对位（如果玻璃要跟 DOM 布局走，每帧同步 getBoundingClientRect）**。
- [ ] `demo/liquid-glass-web-demo.html` 直接双击打开（file:// 协议）也能跑（不依赖任何外部资源）。

## 一句话记忆

> 网页版液态玻璃 = 造一张"背后内容"纹理（2D canvas 或 FBO），然后在全屏合成 shader 里用 SDF + circleMap 做折射采样；DOM 元素够不着的地方，用 CSS 毛玻璃 + 顶部高光装样子。

## 来源与授权

- 算法来源：`liquid-glass` 2.3.0 技能包（逆向自 Android 应用 HiWear For Watch 的 GlassEglManager / shader，中英双语注释已整理成规范）。
- 本网页版为其平台移植与网页管线整理，演示代码可直接使用、修改。
