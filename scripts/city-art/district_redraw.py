"""
Слои районов крупнее: слой рисунка района (`*-mid`, `*-near` …), перерисованный в 2× по кускам и уменьшенный
обратно до своего размера. Тот же способ, что city_redraw.py (ночи города), но для слоёв 4:3 с прозрачностью.

Как:
- образец — слой из git (SAMPLE_REF, до замены); для модели кусок показывается поверх слоёв позади
  (небо + дальний план — тот же рисунок, что на экране), чтобы модель видела целую картину;
- `crops`: 3 × 3 куска 5/12 ширины и высоты слоя (с перекрытием), увеличенные ×2 — образцы для модели;
  каждый кусок перерисован моделью «тот же кадр, чётче» (ничего не двигать, пустые экраны оставить пустыми) —
  tile-X-Y.jpg (лежат у бота, в репозиторий не кладутся);
- `assemble`: кусок подгоняется к ×2-образцу (аффинное ECC + плотный поток DIS); берутся только мелкие детали
  (σ = 3 px при 2×); цвет, свет и настроение — нынешнего рисунка; где кусок расходится с образцом или сдвинут
  > 3–6 px, деталь гасится; швы — плавно. Деталь только там, где слой непрозрачен (альфа ≥ 0.98, сжатая на ~2 px):
  края силуэта и прозрачность (альфа) — байт-в-байт прежние. Рекламные места (SURFACES в lib/districts.ts) —
  без детали: там пустая панель под объявление;
- `check`: сдвиг до 40 углов слоя против образца, px слоя.
Запуск (numpy, scipy, pillow, opencv-python):
  python3 scripts/city-art/district_redraw.py crops LAYER OUT        # LAYER, напр. rows-night-mid
  python3 scripts/city-art/district_redraw.py assemble LAYER TILES OUT   # -> LAYER-q92/-q88/-q85/-q80.webp (в игре — q80,
                                                                         #    как были закодированы прежние слои)
  python3 scripts/city-art/district_redraw.py check LAYER TRIAL.webp
"""
import io, json, os, subprocess, sys
import numpy as np, cv2
from PIL import Image

cv2.setNumThreads(1)  # повторный запуск — те же байты

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_REF = "6e2cc76"
REL = "frontend/src/assets/districts/{n}.webp"
S, SIG = 2, 3.0
# рекламные места на слое «улица» (доли рисунка; как SURFACES в lib/districts.ts) — там остаётся рисунок
SURF = {
    "rows": [(0.423, 0.398, 0.16, 0.174), (0.395, 0.588, 0.228, 0.058), (0.288, 0.554, 0.066, 0.076), (0.535, 0.27, 0.09, 0.09)],
    "port": [(0.19, 0.20, 0.30, 0.13), (0.295, 0.413, 0.082, 0.067), (0.656, 0.412, 0.0625, 0.056), (0.846, 0.366, 0.125, 0.087)],
    "arena": [(0.3976, 0.2731, 0.2101, 0.1528), (0.3785, 0.4676, 0.2465, 0.0417), (0.4358, 0.5671, 0.1319, 0.0509), (0.4549, 0.0185, 0.0903, 0.0799)],
}
PAD = 0.006  # поле вокруг места


def git_img(n):
    ref = os.environ.get("SAMPLE_REF", SAMPLE_REF)
    raw = subprocess.check_output(["git", "-C", HERE, "show", f"{ref}:{REL.format(n=n)}"])
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def backdrop(n):
    """слой поверх слоёв позади (как на экране, приведённых к размеру слоя) — образец для модели"""
    d, art, layer = n.split("-")
    im = git_img(n)
    below = {"mid": ["sky", "far"], "near": ["sky", "far", "mid"], "far": ["sky"]}.get(layer, [])
    base = Image.new("RGBA", im.size, (0, 0, 0, 255))
    for b in below:
        base.alpha_composite(git_img(f"{d}-{art}-{b}").resize(im.size, Image.LANCZOS))
    base.alpha_composite(im)
    return im, base.convert("RGB")


def grid(Wl, Hl):
    tw, th = round(Wl * 5 / 12), round(Hl * 5 / 12)
    xs = [0, (Wl - tw) // 2, Wl - tw]; ys = [0, (Hl - th) // 2, Hl - th]
    return tw, th, [(x, y) for y in ys for x in xs]


def crops(n, out):
    os.makedirs(out, exist_ok=True)
    im, ref = backdrop(n)
    tw, th, tiles = grid(*im.size)
    a = np.asarray(im)[..., 3]
    for x, y in tiles:
        frac = float((a[y:y + th, x:x + tw] > 250).mean())
        if frac < 0.03: print("skip", x, y, frac); continue
        ref.crop((x, y, x + tw, y + th)).resize((tw * S, th * S), Image.LANCZOS).save(f"{out}/tile-{x}-{y}-ref.png")
    print(json.dumps({"size": im.size, "tile": [tw, th]}))


def assemble(n, tdir, out, flow_on=True):
    os.makedirs(out, exist_ok=True)
    im, base = backdrop(n)
    Wl, Hl = im.size
    tw, th, tiles = grid(Wl, Hl)
    ref = np.asarray(base.resize((Wl * S, Hl * S), Image.LANCZOS), np.float32) / 255
    Hh, Wh = ref.shape[:2]
    acc = np.zeros_like(ref); wsum = np.zeros((Hh, Wh), np.float32)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    gy = lambda a: (cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), (0, 0), 2) * 255).astype(np.uint8)
    a_full = np.asarray(im)[..., 3]
    stats = {}
    for x, y in tiles:
        f = f"{tdir}/tile-{x}-{y}.jpg"
        if not os.path.exists(f): continue
        g = np.asarray(Image.open(f).convert("RGB").resize((tw * S, th * S), Image.LANCZOS), np.float32) / 255
        r = ref[y * S:(y + th) * S, x * S:(x + tw) * S]
        M = np.eye(2, 3, dtype=np.float32)
        # подгонка только по непрозрачной части слоя: небо позади — не его рисунок, модель его перерисовывает свободно
        em = cv2.resize(((a_full[y:y + th, x:x + tw] > 250) * 255).astype(np.uint8), (tw * S, th * S), interpolation=cv2.INTER_NEAREST)
        try:
            _, M = cv2.findTransformECC(gy(r).astype(np.float32), gy(g).astype(np.float32), M, cv2.MOTION_AFFINE,
                                        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-5), em, 5)
        except cv2.error:
            pass
        # подгонка ушла (мало непрозрачного в куске) — без неё; дальше поток и отбраковка
        if abs(M[0, 2]) > 8 * S or abs(M[1, 2]) > 8 * S or abs(np.sqrt(abs(np.linalg.det(M[:, :2]))) - 1) > 0.03:
            M = np.eye(2, 3, dtype=np.float32)
        g = cv2.warpAffine(g, M, (g.shape[1], g.shape[0]), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
        flow = cv2.GaussianBlur(dis.calc(gy(r), gy(g), None), (0, 0), 6) if flow_on else np.zeros(r.shape[:2] + (2,), np.float32)
        mag = np.hypot(flow[..., 0], flow[..., 1]) / S
        hh, ww = flow.shape[:2]
        gx, gyy = np.meshgrid(np.arange(ww, dtype=np.float32), np.arange(hh, dtype=np.float32))
        gw = cv2.remap(g, gx + flow[..., 0], gyy + flow[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        hp = gw - cv2.GaussianBlur(gw, (0, 0), SIG)
        de = cv2.GaussianBlur(np.abs(cv2.GaussianBlur(r, (0, 0), SIG) - cv2.GaussianBlur(gw, (0, 0), SIG)).mean(2), (0, 0), 6)
        conf = np.clip(1 - (de - 0.06) / 0.08, 0, 1) * np.clip(1 - (mag - 3) / 3, 0, 1)
        fy = np.ones(hh, np.float32); fx = np.ones(ww, np.float32); R = 60
        ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, R))
        if x > 0: fx[:R] = ramp
        if x + tw < Wl: fx[-R:] = ramp[::-1]
        if y > 0: fy[:R] = ramp
        if y + th < Hl: fy[-R:] = ramp[::-1]
        w = conf * fy[:, None] * fx[None, :]
        sl = (slice(y * S, (y + th) * S), slice(x * S, (x + tw) * S))
        acc[sl] += hp * w[..., None]; wsum[sl] += w
        stats[f"{x},{y}"] = {"affine_shift_px": [round(float(M[0, 2]) / S, 2), round(float(M[1, 2]) / S, 2)],
                             "affine_scale": round(float(np.sqrt(abs(np.linalg.det(M[:, :2])))), 4),
                             "flow_med_px": round(float(np.median(mag)), 2), "flow_p95_px": round(float(np.percentile(mag, 95)), 2),
                             "rejected_frac": round(float((conf < 0.5).mean()), 3)}
    detail = acc / np.maximum(wsum, 1e-3)[..., None] * np.clip(wsum, 0, 1)[..., None]
    # где брать деталь: непрозрачная часть слоя, сжатая на ~2 px, без рекламных мест
    a = np.asarray(im)[..., 3].astype(np.float32) / 255
    solid = cv2.erode((a >= 0.98).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32)
    reg = cv2.GaussianBlur(cv2.resize(solid, (Wh, Hh), interpolation=cv2.INTER_LINEAR), (0, 0), 1.5)
    kill = np.zeros((Hh, Wh), np.float32)
    d, art, layer = n.split("-")
    if layer == "mid":
        for sx, sy, sw, sh in SURF[d]:
            kill[int((sy - PAD) * Hh):int((sy + sh + PAD) * Hh), int((sx - PAD) * Wh):int((sx + sw + PAD) * Wh)] = 1
    reg *= 1 - cv2.GaussianBlur(kill, (0, 0), 4)
    rgb_hi = np.asarray(im.convert("RGB").resize((Wh, Hh), Image.LANCZOS), np.float32) / 255
    hi = np.clip(rgb_hi + detail * reg[..., None], 0, 1)
    lo = cv2.resize(hi, (Wl, Hl), interpolation=cv2.INTER_AREA)
    # прежняя картинка там, где деталь не бралась (края, прозрачность) — те же пиксели
    reg_lo = cv2.resize(reg, (Wl, Hl), interpolation=cv2.INTER_AREA)[..., None]
    old = np.asarray(im.convert("RGB"), np.float32) / 255
    lo = old * (1 - reg_lo) + lo * reg_lo
    rgba = np.dstack([(np.clip(lo, 0, 1) * 255 + 0.5).astype(np.uint8), np.asarray(im)[..., 3]])
    o = Image.fromarray(rgba, "RGBA")
    o.save(f"{out}/{n}-redraw.png")
    Image.fromarray((np.clip(hi, 0, 1) * 255 + 0.5).astype(np.uint8)).save(f"{out}/{n}-redraw-2x.png")
    for q in (92, 88, 85, 80): o.save(f"{out}/{n}-q{q}.webp", quality=q, method=6, exact=True)
    sizes = {f: os.path.getsize(f"{out}/{f}") for f in sorted(os.listdir(out)) if f.endswith(".webp")}
    print(json.dumps({"tiles": stats, "sizes": sizes}, indent=1))


def check(n, trial):
    a = np.asarray(git_img(n).convert("L"), np.float32) / 255
    b = np.asarray(Image.open(trial).convert("L"), np.float32) / 255
    al = np.asarray(git_img(n))[..., 3]
    m = ((al > 250) * 255).astype(np.uint8); m[:30] = 0; m[-30:] = 0; m[:, :30] = 0; m[:, -30:] = 0
    pts = cv2.goodFeaturesToTrack((a * 255).astype(np.uint8), 40, 0.05, 40, mask=m)
    res, r = {}, 20
    for i, ((x, y),) in enumerate(pts if pts is not None else []):
        x, y = int(x), int(y)
        if x - r - 8 < 0 or y - r - 8 < 0 or x + r + 8 > a.shape[1] or y + r + 8 > a.shape[0]: continue
        pa = cv2.GaussianBlur(a[y - r:y + r, x - r:x + r], (0, 0), 1.0); best = (1e9, 0, 0)
        for dy in range(-6, 7):
            for dx in range(-6, 7):
                q = cv2.GaussianBlur(b[y - r + dy:y + r + dy, x - r + dx:x + r + dx], (0, 0), 1.0)
                e = float(np.mean((pa - pa.mean() - (q - q.mean())) ** 2))
                if e < best[0]: best = (e, dx, dy)
        res[f"c{i}@{x},{y}"] = [best[1], best[2]]
    alpha_same = bool((np.asarray(Image.open(trial).convert("RGBA"))[..., 3] == al).all())
    print(json.dumps({"n": len(res), "max": max(float(np.hypot(*v)) for v in res.values()) if res else None,
                      "alpha_identical": alpha_same}))


if __name__ == "__main__":
    cmd, n = sys.argv[1], sys.argv[2]
    if cmd == "crops": crops(n, sys.argv[3])
    elif cmd == "assemble": assemble(n, sys.argv[3], sys.argv[4], os.environ.get("FLOW", "1") == "1")
    elif cmd == "check": check(n, sys.argv[3])
