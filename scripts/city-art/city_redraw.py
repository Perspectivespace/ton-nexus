"""
Ночь облика крупнее: нынешний ночной кадр, перерисованный в 2× (1440 × 2560) и уменьшенный до 720 × 1280.
Был t4_redraw.py (#179/#180, T4); теперь для любого облика: --tier N (1–4).

Как:
- образец — ночной кадр облика из git (SAMPLE_REF: T4 — 59df76c, до #180; T1–T3 — 05aa017, до своей замены);
  та же башня, ракурс, места окон, рекламы, голограмм;
- `crops`: шесть кусков кадра 360 × 640 (с перекрытием, полоса города y 180–1140) увеличиваются ×2 —
  образцы для модели изображений; каждый кусок перерисован моделью в 720 × 1280 «тот же кадр, чётче»
  (ничего не двигать, только грани, окна, антенны без лесенки); готовые куски — tile-X-Y.jpg
  (лежат у бота, в репозиторий не кладутся: модель каждый раз рисует чуть иначе);
- `assemble`: каждый кусок подгоняется к ×2-кадру (аффинное ECC + плотный поток DIS, сдвиги в отчёте);
  от куска берутся только мелкие детали (высокие частоты, σ = 3 px при 1440), цвет, свет и настроение —
  нынешней картины; где кусок расходится с кадром или сдвинут > 3–6 px, деталь гасится; швы — плавно;
  в открытом небе деталь не берётся (контур домов — по маске неба облика, расширенной на ~3 px),
  на воде — 40 %; NO_DETAIL[N] — места, где модель изменила форму (антенны, шпили), там остаётся картина;
- `check`: сдвиг ориентиров (T4 — заданные; у всех — ещё до 40 углов кадра) против образца, px кадра 720.
Внешних ассетов нет. Запуск (numpy, scipy, pillow, opencv-python):
  python3 scripts/city-art/city_redraw.py crops N OUT
  python3 scripts/city-art/city_redraw.py assemble N TILES OUT   # -> city-tN-redraw-1440.png/.webp, -720.png, -q92/-q85.webp
  python3 scripts/city-art/city_redraw.py check N TRIAL.png
"""
import json, os, sys
import numpy as np, cv2
from PIL import Image

cv2.setNumThreads(1)  # повторный запуск — те же байты

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# образец — прежняя («мягкая») ночь облика из git: после замены живой city-tN.webp — уже перерисованный кадр
SAMPLE_REF = {1: "05aa017", 2: "05aa017", 3: "05aa017", 4: "59df76c"}
REL = "frontend/src/assets/city/v2/city-t{t}.webp"
W, H, S = 720, 1280, 2
TILES = [(0, 180), (240, 180), (360, 180), (0, 500), (240, 500), (360, 500)]
SIG = 3.0
# x, y, w, h (720): места, где модель изменила форму — там остаётся картина
NO_DETAIL = {1: [], 2: [], 3: [], 4: [(36, 380, 44, 70)]}  # T4: антенны шпиля слева изогнуты/двоятся
# плотный поток по облику: у тёмного T1 фасады почти без текстуры — поток там шумит и гнёт сетку окон,
# поэтому только аффинная подгонка куска
FLOW = {1: False, 2: True, 3: True, 4: True}
TRACK4 = {"crown_ring": (410, 300), "antenna_mid": (400, 225), "antenna_l": (383, 250), "antenna_r": (430, 255),
         "spine_top": (392, 380), "spine_mid": (390, 560), "spine_low": (388, 800), "tower_screen": (465, 832),
         "tower_l_edge": (330, 640), "tower_r_edge": (505, 700), "holo_left": (90, 660), "holo_right": (600, 745),
         "left_spire1": (55, 440), "left_spire2": (130, 470), "left_bldg": (40, 700), "mid_far": (230, 660),
         "right_bldg": (640, 640), "right_windows": (610, 860), "waterline_l": (120, 1015), "waterline_r": (600, 1015),
         "craft": (238, 485), "searchlight_x": (595, 505)}


def live(t):
    import io, subprocess
    ref = os.environ.get("SAMPLE_REF", SAMPLE_REF[t])
    raw = subprocess.check_output(["git", "-C", HERE, "show", f"{ref}:{REL.format(t=t)}"])
    return Image.open(io.BytesIO(raw)).convert("RGB")


def track(t):
    """Ориентиры: T4 — заданные вручную; у всех обликов — до 40 углов кадра в полосе города."""
    g = np.asarray(live(t).convert("L"))
    m = np.zeros_like(g); m[200:1100, 40:680] = 255
    pts = cv2.goodFeaturesToTrack(g, 40, 0.05, 40, mask=m)
    out = {f"c{i}": (int(x), int(y)) for i, ((x, y),) in enumerate(pts if pts is not None else [])}
    if t == 4: out.update(TRACK4)
    return out


def crops(t, out):
    os.makedirs(out, exist_ok=True)
    im = live(t)
    for x, y in TILES:
        im.crop((x, y, x + 360, y + 640)).resize((720, 1280), Image.LANCZOS).save(f"{out}/tile-{x}-{y}-ref.png")


def sky_mask(t):
    a = np.asarray(live(t), np.float32) / 255  # маска по образцу, а не по нынешнему city-tN.webp
    if t == 1:
        from t1_light_frames import sky_matte
        return sky_matte(a @ np.array([.2126, .7152, .0722], dtype=np.float32))
    from t2_t4_light_frames import LUM, final_mask
    return final_mask(t, a, a @ LUM)[0]


def assemble(t, tdir, out):
    os.makedirs(out, exist_ok=True)
    ref = np.asarray(live(t).resize((W * S, H * S), Image.LANCZOS), np.float32) / 255
    Hh, Wh = ref.shape[:2]
    acc = np.zeros_like(ref); wsum = np.zeros((Hh, Wh), np.float32)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    gy = lambda a: (cv2.GaussianBlur(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), (0, 0), 2) * 255).astype(np.uint8)
    stats = {}
    for x, y in TILES:
        g = np.asarray(Image.open(f"{tdir}/tile-{x}-{y}.jpg").convert("RGB").resize((360 * S, 640 * S), Image.LANCZOS), np.float32) / 255
        r = ref[y * S:(y + 640) * S, x * S:(x + 360) * S]
        M = np.eye(2, 3, dtype=np.float32)
        try:
            _, M = cv2.findTransformECC(gy(r).astype(np.float32), gy(g).astype(np.float32), M, cv2.MOTION_AFFINE,
                                        (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-5), None, 5)
        except cv2.error:
            pass
        g = cv2.warpAffine(g, M, (g.shape[1], g.shape[0]), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
        flow = cv2.GaussianBlur(dis.calc(gy(r), gy(g), None), (0, 0), 6) if FLOW[t] else np.zeros(r.shape[:2] + (2,), np.float32)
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
        if x + 360 < W: fx[-R:] = ramp[::-1]
        fy[:R] = ramp; fy[-R:] = ramp[::-1]
        w = conf * fy[:, None] * fx[None, :]
        sl = (slice(y * S, (y + 640) * S), slice(x * S, (x + 360) * S))
        acc[sl] += hp * w[..., None]; wsum[sl] += w
        stats[f"{x},{y}"] = {"affine_scale": round(float(np.sqrt(abs(np.linalg.det(M[:, :2])))), 4),
                             "affine_shift_px720": [round(float(M[0, 2]) / S, 2), round(float(M[1, 2]) / S, 2)],
                             "flow_med_px720": round(float(np.median(mag)), 2), "flow_p95_px720": round(float(np.percentile(mag, 95)), 2),
                             "rejected_frac": round(float((conf < 0.5).mean()), 3)}
    detail = acc / np.maximum(wsum, 1e-3)[..., None] * np.clip(wsum, 0, 1)[..., None]
    sky = cv2.resize(sky_mask(t).astype(np.float32), (Wh, Hh), interpolation=cv2.INTER_LINEAR)
    bld = cv2.GaussianBlur(cv2.dilate((sky < 0.5).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(np.float32), (0, 0), 2)
    water = np.clip((np.arange(Hh, dtype=np.float32)[:, None] / S - 1012) / 12, 0, 1)
    reg = bld * (1 - 0.6 * water)
    kill = np.zeros((Hh, Wh), np.float32)
    for bx, by, bw, bh in NO_DETAIL[t]: kill[by * S:(by + bh) * S, bx * S:(bx + bw) * S] = 1
    reg *= 1 - cv2.GaussianBlur(kill, (0, 0), 4)
    hi = Image.fromarray((np.clip(ref + detail * reg[..., None], 0, 1) * 255 + 0.5).astype(np.uint8))
    hi.save(f"{out}/city-t{t}-redraw-1440.png"); hi.save(f"{out}/city-t{t}-redraw-1440.webp", quality=92, method=6)
    lo = hi.resize((W, H), Image.LANCZOS); lo.save(f"{out}/city-t{t}-redraw-720.png")
    for q in (92, 85): lo.save(f"{out}/city-t{t}-redraw-q{q}.webp", quality=q, method=6)
    sizes = {f: os.path.getsize(f"{out}/{f}") for f in sorted(os.listdir(out)) if f.endswith(".webp")}
    print(json.dumps({"tiles": stats, "sizes": sizes}, indent=1))


def check(t, trial):
    a = np.asarray(live(t).convert("L"), np.float32) / 255
    im = Image.open(trial).convert("L")
    if im.size != (W, H): im = im.resize((W, H), Image.LANCZOS)
    b = np.asarray(im, np.float32) / 255
    res, r = {}, 24
    for k, (x, y) in track(t).items():
        pa = cv2.GaussianBlur(a[y - r:y + r, x - r:x + r], (0, 0), 1.0); best = (1e9, 0, 0)
        for dy in range(-8, 9):
            for dx in range(-8, 9):
                q = cv2.GaussianBlur(b[y - r + dy:y + r + dy, x - r + dx:x + r + dx], (0, 0), 1.0)
                e = float(np.mean((pa - pa.mean() - (q - q.mean())) ** 2))
                if e < best[0]: best = (e, dx, dy)
        res[k] = [best[1], best[2]]
    print(json.dumps({"shift_px720": res, "max": max(float(np.hypot(*v)) for v in res.values())}))


if __name__ == "__main__":
    cmd = sys.argv[1]
    t = int(sys.argv[2])
    if cmd == "crops": crops(t, sys.argv[3])
    elif cmd == "assemble": assemble(t, sys.argv[3], sys.argv[4])
    elif cmd == "check": check(t, sys.argv[3])
