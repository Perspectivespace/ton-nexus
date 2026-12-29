// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  IMAGE_INPUT_MAX_BYTES,
  IMAGE_MAX_LONG_SIDE,
  IMAGE_TARGET_BYTES,
  compressImageForUpload,
  compressPasses,
  fitLongSide,
  needsCompress,
} from "./compressImage";

function fakeFile(size: number, type = "image/png", name = "shot.png"): File {
  const f = new File([new Uint8Array(Math.min(size, 16))], name, { type });
  Object.defineProperty(f, "size", { value: size });
  return f;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("fitLongSide / needsCompress", () => {
  it("уменьшает длинную сторону и сохраняет пропорцию", () => {
    expect(fitLongSide(1170, 2532, 1920)).toEqual({ w: 887, h: 1920 });
    expect(fitLongSide(1080, 1920, 1920)).toEqual({ w: 1080, h: 1920 });
    expect(fitLongSide(800, 600, 1920)).toEqual({ w: 800, h: 600 });
  });

  it("сжимает файлы больше цели или с слишком длинной стороной", () => {
    expect(needsCompress({ size: 1.2 * 1024 * 1024 })).toBe(true);
    expect(needsCompress({ size: 200_000 }, 1170, 2532)).toBe(true);
    expect(needsCompress({ size: 200_000 }, 1080, 1920)).toBe(false);
    expect(IMAGE_MAX_LONG_SIDE).toBe(1920);
    expect(IMAGE_TARGET_BYTES).toBe(800 * 1024);
  });

  it("план сжатия идёт от мягкого к жёсткому", () => {
    const passes = compressPasses();
    expect(passes[0]).toEqual({ maxSide: 1920, quality: 0.82 });
    expect(passes.at(-1)).toEqual({ maxSide: 1024, quality: 0.42 });
    expect(passes.length).toBe(24);
  });
});

describe("compressImageForUpload", () => {
  it("маленький файл без canvas не трогает", async () => {
    const f = fakeFile(120_000);
    await expect(compressImageForUpload(f)).resolves.toBe(f);
  });

  it("большой файл без декодера не отправляет и даёт понятную ошибку", async () => {
    const f = fakeFile(1.2 * 1024 * 1024);
    await expect(compressImageForUpload(f, { tooLargeMessage: "Файл слишком большой, попробуй другой скриншот" })).rejects.toThrow(
      /слишком большой/,
    );
  });

  it("вход больше 12 МБ отвергает до сжатия", async () => {
    const f = fakeFile(IMAGE_INPUT_MAX_BYTES + 1);
    await expect(compressImageForUpload(f, { tooLargeMessage: "too big" })).rejects.toThrow("too big");
  });

  it("canvas: телефонный PNG 1.2 МБ ужимается ниже 800 КБ, тип JPEG/WebP", async () => {
    const src = fakeFile(1.2 * 1024 * 1024, "image/png", "phone.png");
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn(async () => ({ width: 1170, height: 2532, close: vi.fn() })),
    );

    const proto = HTMLCanvasElement.prototype as HTMLCanvasElement & {
      getContext: typeof HTMLCanvasElement.prototype.getContext;
      toBlob: typeof HTMLCanvasElement.prototype.toBlob;
    };
    vi.spyOn(proto, "getContext").mockReturnValue({
      fillStyle: "",
      fillRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(proto, "toBlob").mockImplementation(function (this: HTMLCanvasElement, cb, type, quality) {
      const q = typeof quality === "number" ? quality : 0.8;
      const side = Math.max(this.width, this.height);
      const size = Math.round(side * q * 280);
      const blob = new Blob([new Uint8Array(Math.max(32, size))], { type: type || "image/jpeg" });
      Object.defineProperty(blob, "size", { value: Math.max(32, size) });
      cb(blob);
    });

    const out = await compressImageForUpload(src, { tooLargeMessage: "too big" });
    expect(out).not.toBe(src);
    expect(out.size).toBeLessThanOrEqual(IMAGE_TARGET_BYTES);
    expect(["image/jpeg", "image/webp"]).toContain(out.type);
    expect(createImageBitmap).toHaveBeenCalled();
    const opts = (createImageBitmap as unknown as ReturnType<typeof vi.fn>).mock.calls[0][1];
    expect(opts).toEqual({ imageOrientation: "from-image" });
  });

  it("если даже жёсткое сжатие не укладывается в цель — ошибка, исходник не возвращается", async () => {
    const src = fakeFile(1.2 * 1024 * 1024);
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn(async () => ({ width: 2000, height: 4000, close: vi.fn() })),
    );
    const proto = HTMLCanvasElement.prototype;
    vi.spyOn(proto, "getContext").mockReturnValue({
      fillStyle: "",
      fillRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    vi.spyOn(proto, "toBlob").mockImplementation(function (cb, type) {
      const blob = new Blob([new Uint8Array(16)], { type: type || "image/jpeg" });
      Object.defineProperty(blob, "size", { value: 900 * 1024 });
      cb(blob);
    });

    await expect(compressImageForUpload(src, { tooLargeMessage: "still too big" })).rejects.toThrow("still too big");
  });
});
