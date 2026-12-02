#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
液态玻璃（网页版）CPU 数值验证
把 demo 合成 shader 的数学逐像素复刻（numpy 向量化），在合成背景上渲染玻璃。
检查项：
  [1] 无 NaN
  [2] 中心 identity 带（fill/face/rim 全关，-sd > h+2 处与背景逐像素一致）
  [3] 折射公式抽查（纯折射渲染：out(y) == scene(y - d(u))，验证 circleMap 位移）
  [4] 亮线被边缘掰弯（纯折射：玻璃内亮线视觉位移 ≠ 0，玻璃外为 0）
  [5] rim 上下不对称（避开亮线，用无亮线背景测）
  [6] 折射带像素占比
用法：python3 verify-cpu.py [输出目录]   （产出 verify.png / verify_report.txt）
"""
import sys, os
import numpy as np
from PIL import Image

outdir = sys.argv[1] if len(sys.argv) > 1 else "."
os.makedirs(outdir, exist_ok=True)
W, H = 560, 340
# ---- 观感参数（与 demo 默认一致；本脚本 dpr=1，单位=物理像素）----
H_BAND, AMOUNT, DEPTH, RIM = 24.0, 38.0, 0.25, 0.55
FILL_W = (0.15, 0.15, 0.45)                # D, L, N
FACE   = (0.0, 1.0, 1.05, 0.18)            # black, white, sat, fillAlpha
ROLL   = 0.8

# ---- 形状（物理像素，y-up 坐标）----
CARD = dict(cx=170.0, cy=195.0, hw=100.0, hh=56.0, r=26.0)
FAB  = dict(cx=400.0, cy=105.0, r=52.0)

xs, ys = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
Yup = (H - 1) - ys                        # 行 0 = 顶部 → y-up 世界坐标

def make_scene(with_lines=True):
    def lerp(a, b, t): return a + (b - a) * t
    t = (xs / (W - 1) + (1.0 - Yup / (H - 1))) * 0.5
    img = np.empty((H, W, 3))
    img[..., 0] = lerp(0.404, 0.463, t)   # #667eea → #764ba2
    img[..., 1] = lerp(0.494, 0.294, t)
    img[..., 2] = lerp(0.918, 0.635, t)
    img += 0.07 * (((xs + Yup) % 44.0) < 10.0)[..., None]          # 斜条纹
    checker = ((xs.astype(int) // 24 + Yup.astype(int) // 24) % 2 == 0)
    img += 0.05 * checker[..., None]                               # 棋盘
    for cx, cy, r, col in [(W*0.16, H*0.72, 30, (1.0, 0.67, 0.31)),
                           (W*0.86, H*0.78, 26, (0.31, 0.86, 1.0)),
                           (W*0.52, H*0.88, 22, (0.47, 1.0, 0.59))]:
        m = (np.hypot(xs - cx, Yup - cy) <= r)[..., None]
        img = img * (1 - m * 0.85) + np.array(col) * (m * 0.85)
    if with_lines:                                                 # 亮线（验证物）
        line_h = (np.abs(Yup - H * 0.42) <= 1.5)[..., None]
        line_v = (np.abs(xs - W * 0.5) <= 1.0)[..., None]
        img = img * (1 - 0.95 * line_h) + 0.95 * line_h
        img = img * (1 - 0.80 * line_v) + 0.80 * line_v
    return np.clip(img, 0.0, 1.0)

SCENE_LINES = make_scene(True)
SCENE_PLAIN = make_scene(False)

def safe_norm(vx, vy):
    l = np.hypot(vx, vy)
    ok = l > 1e-5
    return (np.where(ok, vx / np.maximum(l, 1e-12), 0.0),
            np.where(ok, vy / np.maximum(l, 1e-12), 0.0))

def circle_map(x): return 1.0 - np.sqrt(np.maximum(0.0, 1.0 - x * x))

def sdf_grad_rounded_rect(px, py, c):
    hs = np.array([c['hw'], c['hh']]); r = min(c['r'], hs.min())
    qx, qy = np.abs(px) - (hs[0] - r), np.abs(py) - (hs[1] - r)
    outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) - r
    inside = np.minimum(np.maximum(qx, qy), 0.0)
    sd = outside + inside
    sx, sy = np.sign(px), np.sign(py)
    corner = (qx >= 0) | (qy >= 0)
    gxn, gyn = safe_norm(np.maximum(qx, 0), np.maximum(qy, 0))
    gx_c, gy_c = sx * gxn, sy * gyn
    gx_e = np.where(qy <= qx, sx, 0.0)
    gy_e = np.where(qy <= qx, 0.0, sy)
    return sd, np.where(corner, gx_c, gx_e), np.where(corner, gy_c, gy_e)

def sample(img, sx, sy):
    xi = np.clip(np.rint(sx).astype(int), 0, W - 1)
    yi = np.clip(np.rint((H - 1) - sy).astype(int), 0, H - 1)   # y-up → 行号
    return img[yi, xi]

def luma(c): return c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722

def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)

def apply_glass(base, scene, shape, circle=False, fill_on=True, face_on=True, rim_on=True):
    px, py = xs - shape['cx'], Yup - shape['cy']
    if circle:
        sd = np.hypot(px, py) - shape['r']
        gx, gy = safe_norm(px, py)
    else:
        sd, gx, gy = sdf_grad_rounded_rect(px, py, shape)
        nx, ny = safe_norm(px, py)
        gx, gy = safe_norm(gx + DEPTH * nx, gy + DEPTH * ny)
    t = np.clip(1.0 - (-sd) / H_BAND, 0.0, 1.0)
    d = circle_map(t) * AMOUNT
    refr = sample(scene, xs + d * gx, Yup + d * gy)
    direct = sample(scene, xs.astype(float), Yup.astype(float))
    c = refr.copy()
    if fill_on:
        D, L, N = FILL_W
        b = D * np.minimum(refr, direct) + L * np.maximum(refr, direct) + (1 - D - L) * refr
        c = b + N * (direct - b)
    if face_on:
        Li = luma(c)
        gain = np.clip(1.0 - Li * ROLL, 0.0, 1.0)
        k = 1.0 + 0.3 * (1.0 - gain)
        c = (Li * gain)[..., None] + k[..., None] * (c - (Li * gain)[..., None])
        Li = luma(c)
        blk, wht, sat, fal = FACE
        c = blk + Li[..., None] * (wht - blk) + (c - Li[..., None]) * sat
        c = c + (1.0 - c) * fal
    if rim_on:
        rim = 1.0 - smoothstep(0.0, H_BAND * 0.15, -sd)
        npx, npy = safe_norm(px, py)
        top = 1.0 - 0.45 * smoothstep(-1.0, 1.0, -npy)   # y-up：顶部 bias 大
        c = c + (0.9 * RIM * rim * top)[..., None]
    aa = 1.5 / H
    mask = smoothstep(-aa, aa, sd)
    mask = 1.0 - mask
    return base * (1 - mask[..., None]) + np.clip(c, 0.0, 1.0) * mask[..., None], sd, mask, t

def render(scene, fill_on=True, face_on=True, rim_on=True):
    img = scene.copy()
    img, sd1, m1, t1 = apply_glass(img, scene, CARD, False, fill_on, face_on, rim_on)
    img, sd2, m2, t2 = apply_glass(img, scene, FAB, True, fill_on, face_on, rim_on)
    return img, (sd1, m1, t1), (sd2, m2, t2)

# ================= 检查 =================
report = []
out, (sd1, m1, t1), (sd2, m2, t2) = render(SCENE_LINES)
pure, (psd1, _, _), _ = render(SCENE_LINES, False, False, False)

# [1] NaN
report.append(f"[1] NaN 像素数: {int(np.isnan(out).sum())}（应=0）")

# [2] 中心 identity 带（纯折射，-sd > h+2 应与背景逐像素一致）
deep = (psd1 < -(H_BAND + 2.0))
diff = np.abs(pure - SCENE_LINES)[deep].max() if deep.any() else -1
report.append(f"[2] 卡片中心 identity 带最大偏差: {diff:.8f}（应=0）| 带内像素 {int(deep.sum())}")

# [3] 折射公式抽查：纯折射下 out(x, y_p) == scene(x, y_p + d*grad_y)
#     卡片中心列 x=cx、底边带内（y_p=139+u，grad=(0,-1)），d(u)=circleMap(1-u/h)*amount
report.append("[3] 折射位移公式抽查（卡片中心列，底边带内）:")
col = int(CARD['cx'])
ok_all = True
for u in [2.0, 6.0, 12.0, 20.0]:
    y_p = (CARD['cy'] - CARD['hh']) + u                    # 底边 y=cy-hh=139
    d = circle_map(1.0 - u / H_BAND) * AMOUNT
    row_out = int(round((H - 1) - y_p))
    row_src = int(round((H - 1) - (y_p - d)))
    err = np.abs(pure[row_out, col, :] - SCENE_LINES[row_src, col, :]).max()
    ok = err < 1e-9
    ok_all &= ok
    report.append(f"    u={u:>4.0f}px  d={d:5.2f}px  采样y={y_p - d:7.2f}  偏差={err:.2e}  {'OK' if ok else 'FAIL'}")
u = 40.0
y_p = (CARD['cy'] - CARD['hh']) + u
row_out = int(round((H - 1) - y_p))
err = np.abs(pure[row_out, col, :] - SCENE_LINES[row_out, col, :]).max()
ok_all &= err < 1e-9
report.append(f"    u={u:>4.0f}px（identity 带）       偏差={err:.2e}  {'OK' if err < 1e-9 else 'FAIL'}")

# [4] 亮线掰弯（纯折射）：玻璃内亮线视觉位移 ≠ 0；玻璃外同一亮线不位移
line_y = H * 0.42
def brightest_row(img, x):
    band = (np.abs(Yup[:, x] - line_y) < H_BAND + AMOUNT)
    rows = np.where(band)[0]
    return (H - 1) - rows[np.argmax(luma(img[:, x, :])[band])]
col_in, col_out = int(CARD['cx']), 40
y_in, y_out = brightest_row(pure, col_in), brightest_row(pure, col_out)
report.append(f"[4] 横亮线视觉位置: 玻璃内 x={col_in} → y={y_in:.1f}（位移 {y_in - line_y:+.1f}px，应≠0）")
report.append(f"    玻璃外 x={col_out} → y={y_out:.1f}（位移 {y_out - line_y:+.1f}px，应=0）")

# [5] rim 上下不对称（无亮线背景，避开干扰）
rim_img, _, _ = render(SCENE_PLAIN)
top_row = int(round((H - 1) - (CARD['cy'] + CARD['hh']) + 3))
bot_row = int(round((H - 1) - (CARD['cy'] - CARD['hh']) - 3))
seg = slice(int(CARD['cx'] - CARD['hw'] * 0.5), int(CARD['cx'] + CARD['hw'] * 0.5))
rim_top = luma(rim_img[top_row, seg, :]).mean(); rim_bot = luma(rim_img[bot_row, seg, :]).mean()
report.append(f"[5] rim 上下不对称: 上边 {rim_top:.3f} / 下边 {rim_bot:.3f}（应 上>下）{'OK' if rim_top > rim_bot else 'FAIL'}")

# [6] 折射带占比
inside = ((m1 > 0.5) | (m2 > 0.5))
refr_frac = float(((t1 > 0.01) & (m1 > 0.5)).sum() + ((t2 > 0.01) & (m2 > 0.5)).sum()) / max(int(inside.sum()), 1)
report.append(f"[6] 玻璃内发生折射的像素占比: {refr_frac:.1%}")

# ================= 输出 =================
Image.fromarray((out * 255).astype(np.uint8)).save(os.path.join(outdir, 'verify.png'))
txt = "\n".join(report)
print(txt)
with open(os.path.join(outdir, 'verify_report.txt'), 'w') as f:
    f.write(txt + "\n")
