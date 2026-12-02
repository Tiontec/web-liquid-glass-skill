# CSS / SVG 降级方案：DOM 元素的"液态玻璃"

> When you can't run WebGL — DOM glass that looks the part

玻璃后面是普通 DOM 内容（页面本身就是 HTML）时，WebGL 拿不到"背后内容"纹理，改用 CSS 近似。诚实地说：**CSS 做不出真折射**（没有 SDF 位移采样），但"毛玻璃 + 顶部高光 + 边缘渐变"能骗过 90% 的眼睛。对照：

| 能力 | WebGL 真折射 | CSS backdrop-filter | SVG feDisplacementMap |
|---|---|---|---|
| 边缘放大/弯曲背景 | ✅ | ❌ 只有模糊 | ⚠️ 位移近似（仅 Chromium） |
| 折射带可调（宽度/强度） | ✅ | ❌ | ⚠️ 固定贴图 |
| 顶部不对称 rim | ✅ | ✅（内阴影/渐变模拟） | ✅ |
| 兼容性 | WebGL 1.0 几乎全覆盖 | iOS Safari / Chrome / Firefox 均可 | Chromium 系（Chrome/Edge） |
| 性能 | 单 pass，很好 | 好（层合成） | 一般（大滤镜区域） |
| 对 DOM 内容直接生效 | ❌（要纹理） | ✅ | ⚠️ |

## 1. backdrop-filter 基础配方（毛玻璃 + 玻璃感）

```css
.glass {
  border-radius: 24px;
  /* 毛玻璃本体：模糊 + 提饱和，接近 iOS 材质 */
  -webkit-backdrop-filter: blur(18px) saturate(1.6);
  backdrop-filter: blur(18px) saturate(1.6);
  /* 玻璃"厚度"：极淡的白填充 */
  background: rgba(255, 255, 255, 0.10);
  /* rim 的 CSS 版：顶部亮、底部暗的内发光（inset shadow 可叠多层） */
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.55),   /* 顶部 1px 高光线 */
    inset 0 -1px 0 rgba(255, 255, 255, 0.12),  /* 底部弱高光 */
    inset 0 0 20px rgba(255, 255, 255, 0.08),  /* 边缘内泛光 */
    0 8px 32px rgba(0, 0, 0, 0.25);            /* 投影（可省） */
  border: 1px solid rgba(255, 255, 255, 0.18);
}
```

要点：

- `saturate(1.4~1.8)` 是"Apple 感"的一半来源，只加 blur 不加 saturate 会显得灰。
- 顶部高光用 `inset 0 1px 0 rgba(255,255,255,...)`，底部强度减半——对应真折射 rim 的 `topBias`。
- 深色背景把白填充换成 `rgba(255,255,255,0.06~0.12)` 微调，避免死白。
- **毛玻璃 ≠ 液态玻璃**：`refractionAmount = 0` 的退化档。界面文案和设计稿要分得清。

## 2. 伪折射：SVG feDisplacementMap（仅 Chromium）

思路：给元素生成一张"位移贴图"（SDF 梯度编码进 R/G 通道），`feDisplacementMap` 按贴图扰动 backdrop 采样——用固定贴图近似 SDF 折射。

```html
<svg width="0" height="0" style="position:absolute">
  <filter id="liquid-edge" x="-20%" y="-20%" width="140%" height="140%">
    <!-- dispMap.png：512×512，圆角矩形玻璃形状，边缘一圈 RG 位移场 -->
    <feImage href="dispMap.png" result="map" preserveAspectRatio="none"/>
    <feDisplacementMap in="SourceGraphic" in2="map" scale="24"
                       xChannelSelector="R" yChannelSelector="G"/>
    <feGaussianBlur stdDeviation="0.6"/>
  </filter>
</svg>
<style>
  .glass-displace {
    -webkit-backdrop-filter: url(#liquid-edge) blur(2px);
    backdrop-filter: url(#liquid-edge) blur(2px);
  }
</style>
```

位移贴图生成（对齐真算法）：

1. 对形状算 SDF `sd`，归一化 `t = clamp(1 - (-sd)/h, 0, 1)`；
2. 位移向量 `d = (1 - sqrt(1 - t²)) * amount`（就是 circleMap）× SDF 梯度方向；
3. 把 `(dx/amount*0.5 + 0.5, dy/amount*0.5 + 0.5)` 编码进 R/G（feDisplacementMap 的映射是 `value - 0.5`）。

限制（诚实标注）：`backdrop-filter: url(#filter)` 只有 Chromium 支持；Safari/Firefox 会整条忽略该 backdrop-filter（只剩 background），**必须给 `@supports` 回退**：

```css
.glass-displace { backdrop-filter: blur(14px) saturate(1.5); }             /* 回退 */
@supports (backdrop-filter: url(#liquid-edge)) {
  .glass-displace { backdrop-filter: url(#liquid-edge) blur(2px); }
}
```

## 3. 顶部"液态高光"加强（纯 CSS，任意浏览器）

真折射 rim 的"顶部亮线 + 内泛光"可以单独加强，叠加在配方 1 上：

```css
.glass::before {
  content: "";
  position: absolute; inset: 0;
  border-radius: inherit;
  padding: 1px;                          /* 描边宽度 */
  background: linear-gradient(135deg,
      rgba(255,255,255,0.7), rgba(255,255,255,0.1) 40%,
      rgba(255,255,255,0.05) 60%, rgba(255,255,255,0.35));
  -webkit-mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
  -webkit-mask-composite: xor;
          mask: linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0);
          mask-composite: exclude;       /* 只留 1px 渐变描边 */
  pointer-events: none;
}
```

## 4. 选型建议

- 全屏 canvas / 大屏可视化 / 想要能拖动、能实时变的"作品级"玻璃 → **WebGL**（本技能 `webgl-shaders.md`）。
- 设置页、弹窗、卡片这类 DOM 界面，要"看起来像" → **配方 1（+3）**，一行 backdrop-filter 走天下。
- Chromium 定向（Electron、Chrome 扩展、内部工具）想要边缘弯一点 → 配方 2，并保留回退。
- 别忘了 `@supports` 回退和不支持时的样子——玻璃感降级成半透明填充也是可用的。
