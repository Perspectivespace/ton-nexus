/** Последний закрытый номер релиза — на устройстве, без серверной колонки. */
const KEY = "nn-seen-release";

export function readSeenRelease(): number {
  try {
    const n = Number(localStorage.getItem(KEY) || "0");
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
  } catch {
    return 0;
  }
}

export function writeSeenRelease(n: number) {
  try {
    if (n > 0) localStorage.setItem(KEY, String(Math.floor(n)));
  } catch {
    /* private mode */
  }
}
