/** Масштаб просмотра скриншота: щипок и двойной тап, без сторонней библиотеки. */

export const PROOF_ZOOM_MIN = 1;
export const PROOF_ZOOM_MAX = 4;
export const PROOF_ZOOM_DOUBLE = 2.5;

export function clampZoom(scale: number): number {
  if (!Number.isFinite(scale)) return PROOF_ZOOM_MIN;
  return Math.min(PROOF_ZOOM_MAX, Math.max(PROOF_ZOOM_MIN, scale));
}

export function pinchScale(startScale: number, startDist: number, dist: number): number {
  if (!(startDist > 0) || !Number.isFinite(dist)) return clampZoom(startScale);
  return clampZoom(startScale * (dist / startDist));
}

export function pointerDist(a: { x: number; y: number }, b: { x: number; y: number }): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

/** Сдвиг, чтобы увеличенная картинка не уезжала целиком за край. */
export function clampPan(tx: number, ty: number, scale: number, viewW: number, viewH: number): { x: number; y: number } {
  if (scale <= 1) return { x: 0, y: 0 };
  const maxX = ((scale - 1) * viewW) / 2;
  const maxY = ((scale - 1) * viewH) / 2;
  return {
    x: Math.min(maxX, Math.max(-maxX, tx)),
    y: Math.min(maxY, Math.max(-maxY, ty)),
  };
}
