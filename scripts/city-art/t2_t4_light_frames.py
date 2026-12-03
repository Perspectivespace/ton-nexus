"""
Светлые кадры обликов T2–T4: рассвет, день, вечер — новая маска неба вместо столбцовой.

Что было не так (кадры из grade2.py): маска неба строилась по столбцам — в каждом столбце
небо кончалось на первой «текстуре» сверху. Отсюда толстые ложные шпили над коронами,
столбы-«башни» под летящими бортами ночного кадра (борт → до земли всё «здание»), ступеньки
и голубой ореол вокруг башни.

Как теперь (как t1_light_frames.py, но с учётом тёмного ночного неба T2–T4):
- маска: отличие цвета от неба вокруг (небо оценено по надёжному небу старой маски), сетка ×4
  со сглаженным контуром; внутри фасадов с окнами неба нет; небо связно с верхом через проход
  шире ~3 px; здание — только то, что стоит на земле (борта в небе — небо);
- старая маска хороша на боковых гранях фасадов — она остаётся везде, кроме мест, где новая
  уверенно видит небо (ложные шпили, столбы под бортами, ореол);
- над кольцом короны T3/T4 стены нет (ночью там только антенны-линии в 1 px): небо до светящегося
  обода кольца, а антенны и огни — свет ночного кадра поверх неба;
- небо: из прежних кадров там, где старая маска была уверена (в T4 рассвет/день из них вручную
  убраны лучи прожекторов — 68c1317), в прочих местах — та же перекраска фазы (палитры A/D/K
  из t1_light_frames.py), в T4 рассвет/день — достроено из соседнего неба прежнего кадра;
- здания: прежние кадры, где старая маска уверенно видела здание, иначе та же перекраска.
Композиция, ракурс, палитры и размер 720 × 1280 не меняются; ничего не дорисовано.

Прежние кадры берутся из git (по умолчанию 5734aea — до пересборки), поэтому запуск повторяем.
Запуск (numpy, scipy, pillow, opencv-python):
  python3 scripts/city-art/t2_t4_light_frames.py              # перезаписать светлые кадры T2–T4 и dusk-sky-t2..t4
  python3 scripts/city-art/t2_t4_light_frames.py --poly 3     # только напечатать силуэт башни тира (CSS polygon)
  python3 scripts/city-art/t2_t4_light_frames.py --from REF   # другой коммит с прежними кадрами
  python3 scripts/city-art/t2_t4_light_frames.py --only 4 --from 59df76c --prev-night 59df76c --keep-dusk-sky --quality 88
      # T4 после замены ночи на перерисованную в 2× (#180): к прежним светлым кадрам добавляется только разница
      # нового и прежнего ночного кадра (мелкая деталь), прогнанная через ту же перекраску фазы; цвет, небо и
      # палитры — как в #178. --only N — только этот тир; --keep-dusk-sky — не переписывать dusk-sky-tN;
      # --quality Q — качество webp (по умолчанию 92, как в #177/#178; для T4 после #180 — 88: вес закат 129 КБ вместо 164 при q92)
"""
import io, os, subprocess, sys
import numpy as np
import cv2
from PIL import Image
from scipy import ndimage as nd

sys.path.insert(0, os.path.dirname(__file__))
from t1_light_frames import PHASES, QUALITY, ROOT, SRC, grade_parts, top_conn  # noqa: E402

REL = "frontend/src/assets/city/v2"
LUM = np.array([.2126, .7152, .0722], dtype=np.float32)
# параметры маски по тирам: у T3/T4 фасады тёмно-синие, как ночное небо, — край сглажен по вертикали
MATTE = {2: dict(), 3: dict(darkonly=True, close=8, vs=32), 4: dict(darkonly=True, close=8, vs=32)}
# зона короны (x0, x1, верх поиска обода кольца) — над ободом стены нет
CROWN = {3: (350, 470, 268), 4: (350, 470, 268)}
GLOW = {2: 0.0, 3: 0.8, 4: 0.8}
# силуэт башни (--poly): верх — первая строка короны шире 20 px (антенны и шпили выше не входят);
# ниже y = 688 (дымка) — прежний низ силуэта из towerSilhouette.ts
POLY = {
    2: (270, [(521, 703), (525, 1280), (307, 1280)]),
    3: (278, [(513, 704), (517, 1280), (308, 1280)]),
    4: (282, [(517, 696.1), (523, 719), (541, 737), (529, 743), (541, 759), (545, 1280), (307, 1280), (312, 731), (304, 725), (310, 719)]),
}


def load_night(t):
    a = np.asarray(Image.open(os.path.join(SRC, f"city-t{t}.webp")).convert("RGB")).astype(np.float32) / 255
    return a, a @ LUM


def load_prev(t, name, ref):
    raw = subprocess.check_output(["git", "-C", ROOT, "show", f"{ref}:{REL}/city-t{t}-{name}.webp"])
    return np.asarray(Image.open(io.BytesIO(raw)).convert("RGB")).astype(np.float32) / 255


def bot_conn(b):
    lab, _ = nd.label(b)
    return np.isin(lab, np.unique(lab[-1][lab[-1] > 0]))


def column_mask(L, thr=0.03, run=22):
    """Прежняя маска (grade2.py): по столбцам до первой «текстуры» сверху. 1 — небо."""
    H, W = L.shape
    hp = np.abs(L - nd.gaussian_filter(L, 1.2)) / (nd.gaussian_filter(L, 4) + 0.03)
    b = nd.gaussian_filter(hp, 3) > thr
    r = nd.uniform_filter1d(b.astype(np.float32), run, axis=0, origin=-(run // 2)) > 0.8
    hor = int(H * .60); sk = np.full(W, hor)
    for x in range(W):
        idx = np.where(r[:hor, x])[0]
        if len(idx): sk[x] = idx[0]
    sk = nd.median_filter(sk, 5)
    m = np.clip((sk[None, :] - np.arange(H)[:, None]) / 6.0, 0, 1).astype(np.float32)
    return nd.gaussian_filter(m, 1.2) * np.clip((0.60 - np.linspace(0, 1, H)) / 0.07, 0, 1)[:, None]


def sky_matte(a, L, mo, darkonly=False, vs=0, close=0, tex=0.025, ie=7, up=4, thr=0.38, sig=3.0,
              lo=0.14, hi=0.5, soft=0.8):
    """1 — небо. Возвращает маску, оценку цвета ночного неба S и отличие от неба d."""
    H, W = L.shape
    sky0 = nd.binary_erosion(top_conn(mo > 0.99), iterations=3)
    S = np.dstack([cv2.inpaint((np.clip(a[..., c], 0, 1) * 255).astype(np.uint8), (~sky0).astype(np.uint8), 9,
                               cv2.INPAINT_TELEA) for c in range(3)]).astype(np.float32) / 255
    S = nd.gaussian_filter(S, (2, 2, 0))
    d = np.linalg.norm(a - S, axis=2) / np.maximum(np.linalg.norm(S, axis=2), 0.08)
    du = cv2.resize(d, (W * up, H * up), interpolation=cv2.INTER_CUBIC)
    # фасады с окнами — текстура: внутри них неба нет (тёмный фасад ночью бывает цвета неба)
    hp = np.abs(L - nd.gaussian_filter(L, 1.0)); TX = nd.gaussian_filter(hp, 2) / (nd.gaussian_filter(L, 4) + 0.03)
    inner = nd.binary_erosion(nd.binary_fill_holes(nd.binary_closing(TX > tex, iterations=3)), iterations=ie)
    iu = cv2.resize(inner.astype(np.uint8), (W * up, H * up), interpolation=cv2.INTER_NEAREST) > 0
    b = nd.gaussian_filter(((du < thr) & ~iu).astype(np.float32), sig) > 0.5
    b = b & (np.arange(H * up)[:, None] < int(H * up * .62))
    # небо связно с верхом через проход шире ~3 px (узкие щели и блики короны — не небо)
    b = nd.binary_dilation(top_conn(nd.binary_erosion(b, iterations=6, border_value=1)), iterations=6) & b
    bld = bot_conn(~b)  # здание стоит на земле: борта в небе — небо
    if close:
        bld = nd.binary_closing(bld, iterations=close, border_value=1) & ~nd.binary_erosion(b, iterations=close // 2, border_value=1) | bld
    if vs:
        bld = nd.gaussian_filter(bld.astype(np.float32), (vs, 3)) > 0.5  # фасады вертикальные: сглаживаем вдоль высоты
    sky = (1 - bld).reshape(H, up, W, up).mean((1, 3)).astype(np.float32)
    hard = sky < 0.5
    lab, _ = nd.label((d > 0.2) | hard)
    keep = np.isin(lab, np.unique(lab[hard]))
    asoft = np.clip((d - lo) / (hi - lo), 0, 1) * keep * soft  # тонкие антенны — полупрозрачно, только у зданий
    if darkonly:  # только темнее неба (антенны), не ореолы неона
        asoft = asoft * (L < 0.9 * (S @ LUM))
    B = np.clip(np.maximum(1 - sky, asoft), 0, 1)
    fade = np.clip((0.60 - np.linspace(0, 1, H)) / 0.07, 0, 1)[:, None]
    return ((1 - B) * fade).astype(np.float32), S, d


def emission(a, S):
    return np.clip(a - S, 0, 1)


def crown_sky(t, m, E):
    """Над светящимся ободом кольца короны — небо (антенны дорисует свет ночного кадра)."""
    if t not in CROWN: return m
    x0, x1, y1 = CROWN[t]; m = m.copy(); yy = np.arange(m.shape[0])
    Eh = nd.gaussian_filter1d(E @ LUM, 2.0, axis=1)  # антенны (1 px) гаснут, обод кольца остаётся
    top = np.full(x1 - x0, -1)
    for i, x in enumerate(range(x0, x1)):
        h = np.nonzero(Eh[y1 - 4:y1 + 34, x] > 0.22)[0]
        if len(h): top[i] = y1 - 4 + h[0]
    ok = top >= 0; tt = top.astype(np.float32)
    tt[ok] = nd.median_filter(top[ok], 5)
    for i, x in enumerate(range(x0, x1)):
        lim = tt[i] - 1 if ok[i] else y1
        m[:, x] = np.maximum(m[:, x], np.clip(lim - yy + 0.5, 0, 1) * (yy < y1 + 34))
    return m


def final_mask(t, a, L):
    mo = column_mask(L)
    mn, S, d = sky_matte(a, L, mo, **MATTE[t])
    w = np.clip((mn - 0.8) / 0.15, 0, 1)  # старая маска — кроме мест, где новая уверенно видит небо
    E = emission(a, S)
    m = crown_sky(t, mo * (1 - w) + mn * w, E)
    H = L.shape[0]
    air = nd.binary_dilation((d > 0.18) & (mn > 0.5) & (np.arange(H)[:, None] < int(H * .62)), iterations=5)
    return m, mo, E, air


def load_prev_night(t, ref):
    raw = subprocess.check_output(["git", "-C", ROOT, "show", f"{ref}:{REL}/city-t{t}.webp"])
    a = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB")).astype(np.float32) / 255
    return a, a @ LUM


def build(t, name, a, L, m, mo, E, air, ref, prev_night=None):
    F = load_prev(t, name, ref)
    Gs, Gb = grade_parts(a, L, m, PHASES[name])
    if prev_night is not None:  # деталь нового ночного кадра: прежний светлый кадр + (здания нового − здания прежнего)
        a0, L0 = prev_night
        F = np.clip(F + (Gb - grade_parts(a0, L0, m, PHASES[name])[1]), 0, 1)
    oksky = nd.binary_erosion(mo > 0.98, iterations=10, border_value=1)  # без ореола старой маски у края
    INP = cv2.inpaint((F * 255).astype(np.uint8), (~oksky).astype(np.uint8), 5, cv2.INPAINT_NS).astype(np.float32) / 255
    crz = np.zeros(m.shape, bool)
    if t in CROWN:  # небо над кольцом — без ночной «текстуры» от свечения
        x0, x1, y1 = CROWN[t]; crz[:y1 + 34, x0 - 30:x1 + 30] = True
    excl = air | crz
    # где был борт/антенны — гладкое небо из окружающей перекраски (нормированная свёртка)
    kw = nd.gaussian_filter((~excl).astype(np.float32), 6)
    NC = nd.gaussian_filter(Gs * (~excl)[..., None], (6, 6, 0)) / np.maximum(kw, 1e-3)[..., None]
    NC = np.where((kw < 0.05)[..., None], INP, NC)
    S2 = np.where(excl[..., None], NC, Gs)
    if t == 4 and name in ("dawn", "day"):
        S2 = INP  # лучи прожекторов убраны из прежних кадров вручную — небо только из них
    S2 = np.where(crz[..., None], INP, S2)
    wk = nd.gaussian_filter(oksky.astype(np.float32), 3)[..., None] * oksky[..., None]
    SKY = F * wk + S2 * (1 - wk)
    BLD = np.where((mo < 0.02)[..., None], F, Gb)
    mm = m[..., None]
    out = SKY * mm + BLD * (1 - mm)
    if GLOW[t]:  # свет неона ночного кадра поверх светлого неба: антенны, огни; только связанный со зданием
        lit = (E @ LUM) > 0.03  # связность огня с домом: тонкая мачта светит слабо, огонёк на ней — ярко
        lab, _ = nd.label(lit | (m < 0.5)); keep = np.isin(lab, np.unique(lab[m < 0.5])) & lit
        Ek = np.clip(E - nd.gaussian_filter(E, (3, 3, 0)), 0, 1) * 1.6  # линии и огни, без дымки ореола
        Ek = Ek * keep[..., None] * nd.gaussian_filter((~oksky).astype(np.float32), 2)[..., None]
        out = out + GLOW[t] * Ek * mm
    return Image.fromarray((np.clip(out, 0, 1) * 255).round().astype(np.uint8))


if __name__ == "__main__":
    import warnings; warnings.simplefilter("ignore")
    ref = sys.argv[sys.argv.index("--from") + 1] if "--from" in sys.argv else "5734aea"
    if "--poly" in sys.argv:
        from t1_light_frames import tower_polygon
        t = int(sys.argv[sys.argv.index("--poly") + 1]); a, L = load_night(t)
        y0, base = POLY[t]
        print(tower_polygon(final_mask(t, a, L)[0], y0=y0, y1=688, cx=405.0, base=base)); sys.exit()
    only = int(sys.argv[sys.argv.index("--only") + 1]) if "--only" in sys.argv else 0
    q = int(sys.argv[sys.argv.index("--quality") + 1]) if "--quality" in sys.argv else QUALITY
    pn = sys.argv[sys.argv.index("--prev-night") + 1] if "--prev-night" in sys.argv else None
    for t in (2, 3, 4):
        if only and t != only: continue
        a, L = load_night(t)
        prev = load_prev_night(t, pn) if pn else None
        m, mo, E, air = final_mask(t, a, L)
        # маска неба для заката (mask-image по альфе): та же маска, 180 × 320
        a8 = Image.fromarray((m * 255).round().astype(np.uint8)).resize((180, 320), Image.BOX)
        dst = os.path.join(SRC, f"dusk-sky-t{t}.webp")
        if "--keep-dusk-sky" not in sys.argv:
            Image.merge("RGBA", (a8, a8, a8, a8)).save(dst, "WEBP", lossless=True, method=6)
        print(dst, os.path.getsize(dst))
        for name in PHASES:
            dst = os.path.join(SRC, f"city-t{t}-{name}.webp")
            build(t, name, a, L, m, mo, E, air, ref, prev).save(dst, "WEBP", quality=q, method=6)
            print(dst, os.path.getsize(dst))
