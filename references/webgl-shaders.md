# WebGL Shaders（可直接用）

> 与 liquid-glass 2.3.0 的 Android GLES 2.0 shader **同源**（attribute/varying/texture2D 语法，GLSL ES 1.00），做了一次网页化的关键简化：Android 版因为"scissor 裁剪 + 单表面 quad"需要 `btnRect/cropOffset/cropSize` 一堆映射 uniform；网页版全屏合成，玻璃形状直接用**屏幕物理像素**描述，`gl_FragCoord` 一把梭，映射 uniform 全部省掉。

## 1. 顶点 shader（全屏 quad）

```glsl
attribute vec2 a_position;      // -1..1 全屏两三角
void main() { gl_Position = vec4(a_position, 0.0, 1.0); }
```

片元里不传 varying，直接用 `gl_FragCoord.xy`（物理像素，y-up）。quad 索引：`[-1,-1, 1,-1, -1,1, 1,1]`，`TRIANGLE_STRIP`。

## 2. 合成片元 shader（演示 `demo/liquid-glass-web-demo.html` 同款）

支持两种形状：圆角矩形（卡片）与圆/圆弧（FAB），每个形状一次 `applyGlass` 调用。

```glsl
precision highp float;

uniform sampler2D u_scene;   // 背景内容纹理（2D canvas 上传或 FBO）
uniform vec2  u_res;         // 画布物理像素
uniform vec2  u_px;          // 1.0 / u_res，JS 里算好传入

// —— 形状参数（全部物理像素，y-up）——
uniform vec2  u_cardCenter;  // 圆角矩形中心
uniform vec2  u_cardHalf;    // 半宽、半高
uniform float u_cardRadius;  // 圆角（会被夹到 min(半宽,半高)）
uniform vec2  u_fabCenter;   // 圆形 FAB 圆心
uniform float u_fabRadius;

// —— 观感参数 ——
uniform float u_refractionHeight; // 折射带宽度（px）
uniform float u_refractionAmount; // 折射位移强度（px）
uniform float u_depthEffect;      // 深度项 0.2~0.5
uniform float u_rimStrength;      // 0~1
uniform float u_fillOn;           // 1.0 = 启用 fill 混合
uniform float u_faceOn;           // 1.0 = 启用 face 颜色矩阵

float circleMap(float x) { return 1.0 - sqrt(max(0.0, 1.0 - x * x)); }

float sdRoundedRect(vec2 p, vec2 hs, float r) {
    vec2 q = abs(p) - (hs - vec2(r));
    float outside = length(max(q, 0.0)) - r;
    float inside  = min(max(q.x, q.y), 0.0);
    return outside + inside;
}

vec2 gradRoundedRect(vec2 p, vec2 hs, float r) {
    vec2 q = abs(p) - (hs - vec2(r));
    if (q.x >= 0.0 || q.y >= 0.0) return sign(p) * safeNormalize(max(q, 0.0));
    float gx = step(q.y, q.x);
    return sign(p) * vec2(gx, 1.0 - gx);
}

vec2 safeNormalize(vec2 v) {
    float l = length(v);
    return l > 1e-5 ? v / l : vec2(0.0);
}

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

vec2 clampUv(vec2 uv) { return clamp(uv, u_px * 0.5, vec2(1.0) - u_px * 0.5); }
vec3 scene(vec2 uv)  { return texture2D(u_scene, clampUv(uv)).rgb; }

// 单个玻璃形状：输入 base(该像素当前颜色)、centerPx、halfSize(圆形时忽略)、radius、
// circleR > 0 表示圆形。返回叠加玻璃后的颜色。
vec3 applyGlass(vec3 base, vec2 centerPx, vec2 hs, float radius, float circleR) {
    vec2 p = gl_FragCoord.xy - centerPx;          // 形状局部坐标，y-up

    float sd; vec2 grad;
    if (circleR > 0.0) {
        sd = length(p) - circleR;
        grad = safeNormalize(p);
    } else {
        float r = min(radius, min(hs.x, hs.y));   // ★ 单一圆角半径
        sd = sdRoundedRect(p, hs, r);
        grad = safeNormalize(gradRoundedRect(p, hs, r)
                           + u_depthEffect * safeNormalize(p));
    }

    float aa = 1.5 * u_px.y;                      // 抗锯齿遮罩（~1.5px 过渡）
    float mask = 1.0 - smoothstep(-aa, aa, sd);
    if (mask <= 0.0) return base;

    // —— 折射：边缘 t=1 最强，内部 -sd>=h 处 t=0 完全透 ——
    float t = clamp(1.0 - (-sd) / u_refractionHeight, 0.0, 1.0);
    float d = circleMap(t) * u_refractionAmount;
    vec2 refractPx = gl_FragCoord.xy + d * grad;
    vec3 refr = scene(refractPx / u_res);
    vec3 dir  = scene(gl_FragCoord.xy / u_res);

    // —— fill 透亮混合（顺序 1）——
    vec3 c = refr;
    if (u_fillOn > 0.5) {
        vec3 w = vec3(0.15, 0.15, 0.45);          // D, L, N
        vec3 b = w.x * min(refr, dir) + w.y * max(refr, dir)
               + (1.0 - w.x - w.y) * refr;
        c = mix(b, dir, w.z);
    }

    // —— face 颜色矩阵（顺序 2）——
    if (u_faceOn > 0.5) {
        float L = luma(c);
        float roll = 0.8;                         // faceRollOff
        float gain = clamp(1.0 - L * roll, 0.0, 1.0);
        float k = 1.0 + 0.3 * (1.0 - gain);
        c = mix(vec3(L * gain), c * gain, k);
        L = luma(c);
        vec4 mf = vec4(0.0, 1.0, 1.05, 0.18);     // black, white, sat, fillAlpha
        c = mf.x + L * (mf.y - mf.x) + (c - L) * mf.z;
        c = mix(c, vec3(1.0), mf.w);
    }

    // —— rim 边缘光（顺序 3，topBias 按 y-up 坐标：顶部亮）——
    float rim = 1.0 - smoothstep(0.0, u_refractionHeight * 0.15, -sd);
    float topBias = 1.0 - 0.45 * smoothstep(-1.0, 1.0, -safeNormalize(p).y);
    c += vec3(0.9) * u_rimStrength * rim * topBias;

    return mix(base, clamp(c, 0.0, 1.0), mask);
}

void main() {
    vec3 col = scene(gl_FragCoord.xy / u_res);    // 背景
    col = applyGlass(col, u_cardCenter, u_cardHalf, u_cardRadius, 0.0);
    col = applyGlass(col, u_fabCenter,  vec2(0.0), 0.0, u_fabRadius);
    gl_FragColor = vec4(col, 1.0);
}
```

> GLSL ES 1.00 里函数须先定义后使用，把 `safeNormalize` 挪到 `gradRoundedRect` 之前即可（演示文件里已是正确顺序）。

## 3. WebGL2 迁移（3 处）

| ES 1.00（上） | ES 3.00（WebGL2） |
|---|---|
| 文件头无版本号 | 首行 `#version 300 es` |
| `attribute` / `varying` / `gl_FragColor` | `in` / `out vec4 outColor` / `outColor` |
| `texture2D(...)` | `texture(...)` |

其余（SDF、circleMap、材质分层）一字不改。没有 WebGL2 需求就留在 1.00——兼容一切能跑 WebGL 的设备。

## 4. 圆弧胶囊 SDF（进度环 FAB 用）

圆形 FAB 用 `length(p) - radius` 即可；要"部分圆弧 + 胶囊厚度"（进度环、弧形把手）时，换这一套（Android 版第 3 节的同源移植）：

```glsl
uniform vec2  u_arcCenter;
uniform float u_arcRadius;   // 圆弧半径
uniform float u_halfThick;   // 胶囊半厚度
uniform float u_startRad;    // 起始角
uniform float u_endRad;      // 结束角

vec2 nearestOnArc(vec2 q, float r, float a0, float a1) {
    float ang = atan(q.y, q.x);
    float a = clamp(ang, a0, a1);
    return vec2(cos(a), sin(a)) * r;
}

// 替换 applyGlass 里的 sd/grad：
vec2 q = p - u_arcCenter;
vec2 n = nearestOnArc(q, u_arcRadius, u_startRad, u_endRad);
float sd = distance(q, n) - u_halfThick;
vec2 delta = q - n;
vec2 grad = length(delta) > 1e-4 ? delta / length(delta) : safeNormalize(n);
// 注意：完整圆弧(a0=0, a1=2π) + halfThick=半径 = 实心圆盘，与 circle 版等价
```

> 角度区间跨 ±π 时 `clamp(ang, a0, a1)` 会走短路（比如 a0=3.0, a1=4.0 没问题；a0=-3.0, a1=3.0 没问题；a0=2.5, a1=-2.5 要拆成两段或先把 ang 平移到 [a0, a0+2π)）。

## 5. JS 端 uniform 赋值清单

```js
// 全部物理像素（CSS px × dpr）；y 一律 y-up：glY = (cssH - cssY) * dpr
gl.uniform2f(loc.u_res, canvas.width, canvas.height);
gl.uniform2f(loc.u_px, 1 / canvas.width, 1 / canvas.height);

gl.uniform2f(loc.u_cardCenter, card.cx * dpr, (cssH - card.cy) * dpr);
gl.uniform2f(loc.u_cardHalf,   card.hw * dpr, card.hh * dpr);
gl.uniform1f(loc.u_cardRadius, card.r  * dpr);
gl.uniform2f(loc.u_fabCenter,  fab.cx  * dpr, (cssH - fab.cy) * dpr);
gl.uniform1f(loc.u_fabRadius,  fab.r   * dpr);

gl.uniform1f(loc.u_refractionHeight, ui.height  * dpr);  // 默认 24
gl.uniform1f(loc.u_refractionAmount, ui.amount  * dpr);  // 默认 38
gl.uniform1f(loc.u_depthEffect,      ui.depth);          // 默认 0.25
gl.uniform1f(loc.u_rimStrength,      ui.rim);            // 默认 0.55
gl.uniform1f(loc.u_fillOn,           ui.fill ? 1 : 0);
gl.uniform1f(loc.u_faceOn,           ui.face ? 1 : 0);
gl.uniform1i(loc.u_scene, 0);
```

## 6. 关键约定（与 Android 版同源，网页版同样要守）

1. **单一圆角半径**：四角不等会让折射带偏移 ~1px，统一取 max 再夹到 min(w,h)/2。
2. **clamp + 半像素**：`clampUv` 别省，否则玻璃贴边时拉丝/暗边。
3. **identity 带**：`-sd >= refractionHeight` 时 t=0、d=0，中心自动透——不要加分支破坏它，验证时专门检查中心处线是直的。
4. **rim 的 y-up 前提**：`topBias` 用 `gl_FragCoord` 系坐标（y-up）直接成立；换 y-down 坐标系要取反。
5. **`smoothstep` 边界顺序**：edge0 < edge1。`1.0 - smoothstep(0.0, h*0.15, -sd)` 是对的，写反成 `smoothstep(h*0.15, 0.0, ...)` 在部分驱动上是未定义行为（Android 版 2.3.0 勘误的坑，别再踩）。
6. **fill → face → rim 顺序固定**，颠倒会得到错误的明暗（见 material-layering 同名文档）。
