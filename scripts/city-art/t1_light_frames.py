"""
Светлые кадры облика T1 («Прототип»): рассвет, день, вечер — из ночного кадра city-t1.webp.

Ночной кадр — исходная картина. Светлые кадры получаются заменой неба на градиент фазы
и подъёмом теней у зданий (палитры A / D / K ниже — те же, что при первой сборке в октябре).
Раньше маска неба строилась по столбцам (первая «текстура» сверху в каждом столбце) — отсюда
ступеньки, «шпили»-столбцы над короной и полупрозрачные полосы по фасаду башни.
Теперь маска — по яркости относительно неба вокруг, на сетке ×4 со сглаженным контуром
(субпиксельный край), небо — только связное с верхом кадра. Композиция, ракурс, свет, площадь
и все координаты (720 × 1280) не меняются.

Запуск (нужны numpy, scipy, pillow, opencv-python):
  python3 scripts/city-art/t1_light_frames.py            # перезаписать три светлых кадра T1 и dusk-sky-t1
  python3 scripts/city-art/t1_light_frames.py --poly     # только напечатать силуэт башни T1 (CSS polygon)
  python3 scripts/city-art/t1_light_frames.py --mask-from 05aa017 --keep-dusk-sky --quality 88
      # после перерисовки ночи T1 в 2× (#181): маска неба — по прежней ночи из git (контур тот же, что в #177),
      # кадры — перекраска новой ночи; dusk-sky-t1 не переписывается; --quality — качество webp (по умолчанию 92)
"""
import io, subprocess
import os, sys
import numpy as np
import cv2
from PIL import Image
from scipy import ndimage as nd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "frontend", "src", "assets", "city", "v2")
QUALITY = 92  # webp: края шпилей без ступенек сжатия, вес ~30–40 КБ на кадр


def ramp(H, stops):
    y = np.linspace(0, 1, H); out = np.zeros((H, 3), np.float32)
    for c in range(3): out[:, c] = np.interp(y, [s[0] for s in stops], [s[1][c] for s in stops])
    return (out / 255)[:, None, :]


PHASES = {
    "dawn": dict(  # A: мягкий циан сверху → роза → персик у горизонта
        sky=[(0, (118, 186, 222)), (.22, (176, 190, 226)), (.40, (240, 176, 196)), (.55, (255, 192, 168)), (.64, (255, 218, 184))],
        lift=[(0, (40, 52, 96)), (.45, (56, 58, 106)), (.64, (72, 62, 106)), (1, (40, 44, 84))],
        bgain=1.35, haze=(255, 200, 186), hz=.10, refl=.38, cloud=.10),
    "day": dict(  # D: насыщенная бирюза → голубой → тёплый горизонт
        sky=[(0, (36, 150, 232)), (.28, (92, 192, 246)), (.48, (176, 224, 250)), (.58, (255, 222, 196)), (.64, (255, 210, 176))],
        lift=[(0, (18, 70, 120)), (.45, (30, 92, 140)), (.64, (52, 104, 146)), (1, (18, 60, 104))],
        bgain=1.35, haze=(214, 236, 252), hz=.08, refl=.5, cloud=.09, sat=1.3, ax=1),
    "dusk": dict(  # K: индиго → маджента → оранжевый горизонт
        sky=[(0, (30, 26, 84)), (.22, (84, 40, 126)), (.38, (184, 62, 128)), (.50, (246, 104, 96)), (.58, (255, 150, 84)), (.64, (255, 186, 118))],
        lift=[(0, (14, 12, 40)), (.45, (26, 18, 52)), (.64, (48, 26, 60)), (1, (16, 12, 36))],
        bgain=1.25, haze=(255, 130, 96), hz=.08, refl=.55, cloud=.09, sat=1.1, ax=1),
}


def load_night():
    a = np.asarray(Image.open(os.path.join(SRC, "city-t1.webp")).convert("RGB")).astype(np.float32) / 255
    return a, a @ np.array([.2126, .7152, .0722], dtype=np.float32)


def top_conn(b):
    lab, _ = nd.label(b)
    return np.isin(lab, np.unique(lab[0][lab[0] > 0]))


def sky_matte(L, up=4, thr=0.62, sig=3.0, lo=0.5, hi=0.86, soft=0.8):
    """1 — небо, 0 — здания. Край — субпиксельный (сетка ×up), ниже 53–60 % кадра небо уходит в дымку."""
    H, W = L.shape
    yy = np.arange(H)[:, None]
    sky0 = nd.binary_erosion(top_conn((L > 0.2) & (yy < int(H * .62))), iterations=2)
    S = cv2.inpaint((np.clip(L, 0, 1) * 255).astype(np.uint8), (~sky0).astype(np.uint8), 9, cv2.INPAINT_TELEA)
    S = nd.gaussian_filter(S.astype(np.float32) / 255, 2)
    k = L / np.maximum(S, 0.05)  # яркость относительно неба вокруг: здания ≪ 1, небо ≈ 1
    ku = cv2.resize(k, (W * up, H * up), interpolation=cv2.INTER_CUBIC)
    b = nd.gaussian_filter((ku > thr).astype(np.float32), sig) > 0.5  # сглаженный контур без ступенек
    b = top_conn(b & (np.arange(H * up)[:, None] < int(H * up * .62)))
    sky = b.reshape(H, up, W, up).mean((1, 3)).astype(np.float32)
    # дальние светлые дома в дымке и тонкие антенны — полупрозрачно, только у масс зданий
    core = k < 0.78
    lab, _ = nd.label(core)
    core = np.isin(lab, np.unique(lab[-1][lab[-1] > 0]))
    asoft = np.clip((hi - k) / (hi - lo), 0, 1) * nd.binary_dilation(core, iterations=2) * soft
    bld = np.clip(np.maximum(1 - sky, asoft), 0, 1)
    fade = np.clip((0.60 - np.linspace(0, 1, H)) / 0.07, 0, 1)[:, None]
    return ((1 - bld) * fade).astype(np.float32)


def screen(a, b): return 1 - (1 - a) * (1 - b)


def grade_parts(a, L, m, v):
    """Небо и здания фазы по отдельности (уже с насыщенностью) — для смешивания по маске m."""
    H, W, _ = a.shape
    m = m[..., None]
    sky = np.broadcast_to(ramp(H, v["sky"]), a.shape).copy()
    Lb = nd.gaussian_filter(L, 2)
    rm = np.where(m[..., 0] > .5, Lb, np.nan)
    with np.errstate(all="ignore"):
        import warnings; warnings.simplefilter("ignore")
        mu = np.nanmean(rm, 1, keepdims=True); sd = np.nanstd(rm, 1, keepdims=True)
    # строки без неба (ниже дымки) берут статистику последней строки с небом — иначе шов в просветах
    ok = ~np.isnan(mu[:, 0])
    if ok.any():
        idx = np.maximum.accumulate(np.where(ok, np.arange(len(mu)), 0)); idx[:np.argmax(ok)] = np.argmax(ok)
        mu = mu[idx]; sd = sd[idx]
    mu = np.nan_to_num(mu); sd = np.nan_to_num(sd) + 0.02
    tex = np.clip((Lb - mu) / sd, -2.5, 2.5)[..., None] * v["cloud"]
    sky = np.clip(sky + tex * np.array([1, .92, .95]), 0, 1)
    glow = np.clip((L - mu - 0.12) / 0.3, 0, 1)[..., None]
    sky = screen(sky, a * glow * 1.2)
    bld = screen(np.clip(a * v["bgain"], 0, 1), ramp(H, v["lift"]))
    y = np.linspace(0, 1, H)[:, None, None]
    hz = np.exp(-((y - .70) / .06) ** 2) * v["hz"]
    bld = bld * (1 - hz) + np.array(v["haze"]) / 255 * hz
    yl = np.linspace(0, 1, H)
    ys = np.clip((0.64 - (yl - 0.79) * 2.4) if v.get("ax") else (2 * 0.79 - yl), 0, .64)
    refl = np.stack([np.interp(ys, [s[0] for s in v["sky"]], [s[1][c] for s in v["sky"]]) for c in range(3)], -1)[:, None, :] / 255
    st = np.clip((y - .78) / .03, 0, 1)
    bld = bld * (1 - st * v["refl"]) + screen(bld, refl * 0.9) * st * v["refl"]
    return saturate(sky, v), saturate(bld, v)


def saturate(x, v):
    if v.get("sat", 1) != 1:
        lum = (x @ np.array([.2126, .7152, .0722], dtype=np.float32))[..., None]
        x = lum + (x - lum) * v["sat"]
    return x


def grade(a, L, m, v):
    sky, bld = grade_parts(a, L, m, v)
    mm = m[..., None]
    out = sky * mm + bld * (1 - mm)  # насыщенность линейна — порядок со смешиванием не важен
    return Image.fromarray((np.clip(out, 0, 1) * 255).round().astype(np.uint8))


def tower_polygon(m, y0=281, y1=713, cx=407.0, margin=2.0, eps=0.5, base=None):
    """Силуэт башни по маске: края по строкам (субпиксель), запас margin px, упрощение Дугласа — Пекера.
    base — низ силуэта (ниже y1, в дымке) по часовой: правый бок вниз, две точки низа кадра, левый бок вверх."""
    b = 1 - m
    left, right = [], []
    for y in range(y0, y1):
        row = b[y]; x = int(cx)
        while x > 0 and row[x - 1] >= .5: x -= 1
        xl = (x - 1) + (.5 - row[x - 1]) / (row[x] - row[x - 1] + 1e-9)
        x = int(cx)
        while x < len(row) - 2 and row[x + 1] >= .5: x += 1
        xr = x + (row[x] - .5) / (row[x] - row[x + 1] + 1e-9)
        left.append((xl - margin, y)); right.append((xr + margin, y)); cx = (xl + xr) / 2
    top = y0 - margin
    left = [(left[0][0], top)] + left; right = [(right[0][0], top)] + right

    def rdp(p, e):
        p = np.asarray(p, float)
        if len(p) < 3: return p
        a, c = p[0], p[-1]; d = c - a; n = np.hypot(*d) + 1e-9
        dist = np.abs(d[0] * (p[:, 1] - a[1]) - d[1] * (p[:, 0] - a[0])) / n
        i = int(np.argmax(dist))
        return np.vstack([rdp(p[:i + 1], e)[:-1], rdp(p[i:], e)]) if dist[i] > e else np.vstack([a, c])

    ls, rs = rdp(left, eps), rdp(right, eps)
    # ниже 56 % башня в дымке: прежний низ силуэта (низ кадра — ровно две точки)
    base = base or [(523, 742), (527, 1280), (302, 1280), (306, 742)]
    pts = [tuple(ls[0])] + [tuple(p) for p in rs] + base + [tuple(p) for p in ls[::-1][:-1]]
    return "polygon(" + ", ".join(f"{x / 7.2:.2f}% {y / 12.8:.2f}%" for x, y in pts) + ")"


if __name__ == "__main__":
    a, L = load_night()
    if "--mask-from" in sys.argv:  # маска по прежней ночи (из git), перекраска — новой
        ref = sys.argv[sys.argv.index("--mask-from") + 1]
        raw = subprocess.check_output(["git", "-C", ROOT, "show", f"{ref}:frontend/src/assets/city/v2/city-t1.webp"])
        a0 = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB")).astype(np.float32) / 255
        m = sky_matte(a0 @ np.array([.2126, .7152, .0722], dtype=np.float32))
    else:
        m = sky_matte(L)
    q = int(sys.argv[sys.argv.index("--quality") + 1]) if "--quality" in sys.argv else QUALITY
    if "--poly" in sys.argv:
        print(tower_polygon(m)); sys.exit()
    # маска неба для заката (CityDuskSun, mask-image по альфе): та же маска, 180 × 320
    a8 = Image.fromarray((m * 255).round().astype(np.uint8)).resize((180, 320), Image.BOX)
    sky = Image.merge("RGBA", (a8, a8, a8, a8))
    dst = os.path.join(SRC, "dusk-sky-t1.webp")
    if "--keep-dusk-sky" not in sys.argv:
        sky.save(dst, "WEBP", lossless=True, method=6)
    print(dst, os.path.getsize(dst))
    for name, v in PHASES.items():
        dst = os.path.join(SRC, f"city-t1-{name}.webp")
        grade(a, L, m, v).save(dst, "WEBP", quality=q, method=6)
        print(dst, os.path.getsize(dst))
