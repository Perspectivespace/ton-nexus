/**
 * Сжатие скриншота перед загрузкой. Телефонный PNG легко больше 1 МБ, а прокси
 * на стенде может ответить 413 ещё до бэкенда (лимит API — 5 МБ). Canvas
 * перерисовывает пиксели: EXIF/GPS в файл не попадают, поворот из EXIF
 * применяется при декодировании.
 */

export const IMAGE_MAX_LONG_SIDE = 1920;
export const IMAGE_TARGET_BYTES = 800 * 1024;
export const IMAGE_INPUT_MAX_BYTES = 12 * 1024 * 1024;
export const IMAGE_BACKEND_MAX_BYTES = 5 * 1024 * 1024;

const LONG_SIDES = [1920, 1600, 1280, 1024] as const;
const QUALITIES = [0.82, 0.74, 0.66, 0.58, 0.5, 0.42] as const;

export class ImageCompressError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ImageCompressError";
  }
}

/** Размер после уменьшения длинной стороны до maxSide, пропорции те же. */
export function fitLongSide(w: number, h: number, maxSide = IMAGE_MAX_LONG_SIDE): { w: number; h: number } {
  const width = Math.max(1, Math.round(w) || 1);
  const height = Math.max(1, Math.round(h) || 1);
  const side = Math.max(width, height);
  if (side <= maxSide) return { w: width, h: height };
  const k = maxSide / side;
  return { w: Math.max(1, Math.round(width * k)), h: Math.max(1, Math.round(height * k)) };
}

export function needsCompress(file: { size: number }, width?: number, height?: number): boolean {
  if (file.size > IMAGE_TARGET_BYTES) return true;
  if (width && height && Math.max(width, height) > IMAGE_MAX_LONG_SIDE) return true;
  return false;
}

export type CompressPass = { maxSide: number; quality: number };

/** Порядок попыток: сначала крупнее и качественнее, потом жёстче. */
export function compressPasses(): CompressPass[] {
  const out: CompressPass[] = [];
  for (const maxSide of LONG_SIDES) {
    for (const quality of QUALITIES) out.push({ maxSide, quality });
  }
  return out;
}

type Drawable = {
  width: number;
  height: number;
  close?: () => void;
  source: CanvasImageSource;
};

async function decodeImage(file: Blob): Promise<Drawable> {
  if (typeof createImageBitmap === "function") {
    try {
      const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
      return { width: bmp.width, height: bmp.height, close: () => bmp.close(), source: bmp };
    } catch {
      const bmp = await createImageBitmap(file);
      return { width: bmp.width, height: bmp.height, close: () => bmp.close(), source: bmp };
    }
  }
  if (typeof Image === "undefined" || typeof URL === "undefined") {
    throw new ImageCompressError("no-decoder");
  }
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new ImageCompressError("decode"));
      el.src = url;
    });
    return { width: img.naturalWidth || img.width, height: img.naturalHeight || img.height, source: img };
  } finally {
    URL.revokeObjectURL(url);
  }
}

function canvasToBlob(canvas: HTMLCanvasElement, type: string, quality: number): Promise<Blob | null> {
  return new Promise((resolve) => {
    if (typeof canvas.toBlob !== "function") {
      resolve(null);
      return;
    }
    canvas.toBlob((b) => resolve(b), type, quality);
  });
}

async function encodeCanvas(
  source: CanvasImageSource,
  srcW: number,
  srcH: number,
  maxSide: number,
  quality: number,
): Promise<Blob | null> {
  if (typeof document === "undefined") return null;
  const { w, h } = fitLongSide(srcW, srcH, maxSide);
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, w, h);
  ctx.drawImage(source, 0, 0, w, h);
  const webp = await canvasToBlob(canvas, "image/webp", quality);
  const jpeg = await canvasToBlob(canvas, "image/jpeg", quality);
  const candidates = [webp, jpeg].filter((b): b is Blob => !!b && b.size > 0);
  if (!candidates.length) return jpeg && jpeg.size > 0 ? jpeg : webp;
  candidates.sort((a, b) => a.size - b.size);
  return candidates[0];
}

function asFile(blob: Blob, original: File): File {
  const type = blob.type || "image/jpeg";
  const ext = type === "image/webp" ? "webp" : type === "image/png" ? "png" : "jpg";
  const base = (original.name || "screenshot").replace(/\.[^.]+$/, "") || "screenshot";
  return new File([blob], `${base}.${ext}`, { type, lastModified: Date.now() });
}

/**
 * Сжать картинку до цели ≤ ~800 КБ. Маленький файл с нормальной стороной не трогаем
 * (сервер всё равно снимет EXIF). Если после сжатия всё ещё велико — ошибка, файл не отправляем.
 */
export async function compressImageForUpload(
  file: File,
  opts?: { targetBytes?: number; maxLongSide?: number; tooLargeMessage?: string },
): Promise<File> {
  const target = opts?.targetBytes ?? IMAGE_TARGET_BYTES;
  const maxLong = opts?.maxLongSide ?? IMAGE_MAX_LONG_SIDE;
  const tooLarge = opts?.tooLargeMessage ?? "too large";

  if (!file || file.size <= 0) throw new ImageCompressError("empty");
  if (file.size > IMAGE_INPUT_MAX_BYTES) throw new ImageCompressError(tooLarge);

  let decoded: Drawable | null = null;
  try {
    decoded = await decodeImage(file);
  } catch {
    if (file.size <= target) return file;
    throw new ImageCompressError(tooLarge);
  }

  try {
    if (!needsCompress(file, decoded.width, decoded.height) && file.size <= target) {
      return file;
    }
    if (typeof document === "undefined") {
      if (file.size <= target) return file;
      throw new ImageCompressError(tooLarge);
    }

    let best: Blob | null = null;
    for (const pass of compressPasses()) {
      const side = Math.min(pass.maxSide, maxLong);
      const blob = await encodeCanvas(decoded.source, decoded.width, decoded.height, side, pass.quality);
      if (!blob) continue;
      if (!best || blob.size < best.size) best = blob;
      if (blob.size <= target) return asFile(blob, file);
    }

    if (best && best.size <= target) return asFile(best, file);
    if (file.size <= target && (!best || file.size <= best.size)) return file;
    throw new ImageCompressError(tooLarge);
  } finally {
    decoded.close?.();
  }
}
