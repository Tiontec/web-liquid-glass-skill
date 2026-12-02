# WebGL 管线：网页里"背后内容"从哪来

> Web pipeline — the three things that don't exist on Android

Android 版里"背后内容"是一张 bitmap（`BackdropPainter` 画好 → `GLUtils.texImage2D` 上传）。网页版没有现成镜像，这一篇讲清楚三件事：**背景纹理怎么造、坐标系怎么对齐、参数怎么过 DPR**。

## 1. 背景纹理的三个来源

### 方案 A：离屏 2D canvas（演示采用，推荐入门）

用 Canvas2D 画背景（渐变、文字、棋盘、亮线都好画），`texImage2D` 上传成 `content` 纹理：

```js
const bg = document.createElement('canvas');
bg.width  = cssW * dpr;                 // 物理像素尺寸
bg.height = cssH * dpr;
const c = bg.getContext('2d');
c.scale(dpr, dpr);                      // 之后按 CSS px 作画
// ... 画渐变 / 亮线 / 大字 / 棋盘 ...

gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);   // ★ 关键：见第 2 节
gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bg);
```

- 静态背景只上传一次，之后每帧只跑合成 shader——手机上流畅。
- 要动画背景就每帧重画 + 重上传；整屏 `texImage2D` 是这套路里最贵的一步，**能不动就不动**（与 Android 版"演示用静态 bitmap"的结论一致）。

### 方案 B：WebGL 自己画背景 → FBO

背景本身也是 GL 内容（粒子、视频帧、3D 场景）时，先渲到帧缓冲，再把 FBO 颜色attachment当 `content` 纹理读：

```js
// 帧结构
gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
drawBackgroundScene();                  // 背景渲进 FBO
gl.bindFramebuffer(gl.FRAMEBUFFER, null);
drawComposite();                        // 合成 pass：采样 fboTexture 做玻璃
```

- FBO 内容天生是 y 轴向上（GL 约定），**不需要** `UNPACK_FLIP_Y_WEBGL`。
- 注意 `texParameteri` 用 `CLAMP_TO_EDGE` + `LINEAR`；FBO 尺寸要 ≥ 画布尺寸。
- 也可以偷懒用 `gl.copyTexImage2D` 从默认帧缓冲拷，但多一次全屏拷贝，不如直接渲到 FBO。

### 方案 C：DOM 内容 —— WebGL 够不着

浏览器**没有**"把页面 DOM 渲染成纹理"的官方通道（html2canvas 之类是截图近似，慢且有兼容坑）。玻璃后面是普通 DOM 时，别硬上 WebGL，改走 CSS 方案（见 `css-approximations.md`）。

## 2. Y 轴对齐（网页版第一大坑）

同一块屏幕上有三套 y 方向：

| 坐标系 | y 方向 | 原点 |
|---|---|---|
| `gl_FragCoord` / 纹理坐标 v | **向上** | 左下 |
| CSS / `clientY` / 2D canvas 作画 | 向下 | 左上 |
| 2D canvas 像素行序（texImage2D 输入） | 向下 | 左上 |

两条铁律：

1. **`texImage2D(canvas)` 必须配 `gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true)`**，把"行序向下"的图翻成 GL 的 y-up，否则画面上下颠倒、折射方向镜像。
2. **pointer → 纹理坐标换算**（玻璃中心、拖拽位置都走它）：

```js
// CSS px → GL 物理像素（y 翻转）
const glX = clientX * dpr;
const glY = (cssHeight - clientY) * dpr;
```

rim 的 `topBias` 公式（`1.0 - 0.45 * smoothstep(-1.0, 1.0, -normalize(p).y)`）是按 **y-up** 写的：`gl_FragCoord` 直接满足。如果你自己构造的是 y-down 局部坐标，会把 rim 做成"底亮顶暗"，反过来就错了。

> 方案 B（FBO）里背景天生 y-up，但 `gl_FragCoord` 同样 y-up，两者一致，同样不用翻。

## 3. DPR：所有像素参数 × devicePixelRatio

- 画布物理尺寸 = `cssSize × dpr`（`canvas.width/height`），CSS 尺寸不变。
- `refractionHeight / refractionAmount / radius / 中心坐标 / 宽高` 全是**像素单位**，从 slider 或布局拿来后一律 `× dpr`，否则 ×3 屏上折射带只有 ×1 的 1/3 宽，观感缩水。
- `u_res`（分辨率）传物理像素；玻璃宽高也传物理像素，单位自洽。

## 4. 合成输出与 premultipliedAlpha

```js
gl = canvas.getContext('webgl', { alpha: false, antialias: true, premultipliedAlpha: true });
```

- `alpha: false`：玻璃面板本身不透明（折射像替换背景），关掉 alpha 通道可避免与页面合成时出现 fringe，也省一次混合。
- 要输出半透明玻璃（边缘羽化到页面背景上）才用 `alpha: true`，此时输出必须是 **premultiplied**（`rgb × a`），否则浏览器合成会出白边/黑边。
- GLSL ES 1.00 输出前记得 `clamp(c, 0.0, 1.0)`，rim 叠加可能超过 1。

## 5. 采样 clamp 与半像素

与 Android 版同源的坑：

```glsl
vec2 clampUv(vec2 uv) {
    vec2 px = 0.5 / u_res;                       // 半像素
    return clamp(uv, px, vec2(1.0) - px);
}
vec3 scene(vec2 uv) { return texture2D(u_scene, clampUv(uv)).rgb; }
```

- `CLAMP_TO_EDGE` + LINEAR 采样时，贴边会把边缘像素拉出 1px 拉丝；clamp 到"半像素内缩"等价于 Android 版的 `clampCrop(p, cropSize)`。
- 折射位移可能把采样点推出画布（尤其玻璃贴边时），这一步不能省。

## 6. 每帧结构（演示的骨架）

```js
function frame() {
    resizeIfNeeded();          // 检查 css 尺寸 × dpr，变了就重画背景 + 重上传纹理
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.useProgram(prog);
    bindTexture(u_scene, bgTexture);
    setUniforms();             // 玻璃中心/尺寸/参数，全部物理像素
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);   // 全屏 quad，单次 draw
    requestAnimationFrame(frame);
}
```

## 7. 常见坑清单

- [ ] 忘了 `UNPACK_FLIP_Y_WEBGL` → 画面上下颠倒、折射镜像。
- [ ] pointer 的 `clientY` 直接当 GL 的 y → 拖拽方向反了。
- [ ] 参数没乘 dpr → 高分屏上折射带细得看不见。
- [ ] `alpha: true` 却输出非 premultiplied → 玻璃边缘白边。
- [ ] 每帧 `texImage2D` 整屏 2D canvas → 手机发烫（动画背景改走方案 B，在 GL 里动）。
- [ ] 玻璃贴着画布边缘 → 采样越界没 clamp，出现拉丝/暗边。
