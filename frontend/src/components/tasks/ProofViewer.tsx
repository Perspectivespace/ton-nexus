import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { createPortal } from "react-dom";
import { CloseButton } from "@/components/ui/SheetHeader";
import { pushBack } from "@/lib/backButton";
import { haptic } from "@/lib/haptics";
import {
  PROOF_ZOOM_DOUBLE,
  PROOF_ZOOM_MIN,
  clampPan,
  clampZoom,
  pinchScale,
  pointerDist,
} from "@/lib/proofZoom";
import { t } from "@/i18n";

type Pt = { x: number; y: number };

/**
 * Полноэкранный просмотр скриншота внутри Mini App: без внешней ссылки (в WebView Telegram она не открывается).
 * Щипок и двойной тап до 4×, перетаскивание увеличенной картинки. Движение — только transform/opacity.
 */
export function ProofViewer({ src, alt, onClose }: { src: string; alt: string; onClose: () => void }) {
  const stageRef = useRef<HTMLDivElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  const scaleRef = useRef(PROOF_ZOOM_MIN);
  const panRef = useRef({ x: 0, y: 0 });
  const pointers = useRef(new Map<number, Pt>());
  const pinchStart = useRef<{ dist: number; scale: number } | null>(null);
  const panStart = useRef<{ x: number; y: number; px: number; py: number } | null>(null);
  const lastTap = useRef(0);
  const moved = useRef(false);
  const [scaleLabel, setScaleLabel] = useState(PROOF_ZOOM_MIN);

  const apply = useCallback(() => {
    const img = imgRef.current;
    if (!img) return;
    const { x, y } = panRef.current;
    img.style.transform = `translate(${x}px, ${y}px) scale(${scaleRef.current})`;
    setScaleLabel(scaleRef.current);
  }, []);

  const setZoom = useCallback(
    (next: number, pan = panRef.current) => {
      const stage = stageRef.current;
      const scale = clampZoom(next);
      scaleRef.current = scale;
      const w = stage?.clientWidth ?? 360;
      const h = stage?.clientHeight ?? 640;
      panRef.current = clampPan(pan.x, pan.y, scale, w, h);
      apply();
    },
    [apply],
  );

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeRef.current();
    };
    window.addEventListener("keydown", onKey);
    const pop = pushBack(() => closeRef.current());
    apply();
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
      pop();
    };
  }, [apply]);

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture?.(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    moved.current = false;
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      pinchStart.current = { dist: pointerDist(a, b), scale: scaleRef.current };
      panStart.current = null;
    } else if (pointers.current.size === 1) {
      panStart.current = { x: panRef.current.x, y: panRef.current.y, px: e.clientX, py: e.clientY };
    }
  };

  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.current.size >= 2 && pinchStart.current) {
      const [a, b] = [...pointers.current.values()];
      const dist = pointerDist(a, b);
      if (Math.abs(dist - pinchStart.current.dist) > 2) moved.current = true;
      setZoom(pinchScale(pinchStart.current.scale, pinchStart.current.dist, dist));
      return;
    }
    if (pointers.current.size === 1 && panStart.current && scaleRef.current > 1) {
      const dx = e.clientX - panStart.current.px;
      const dy = e.clientY - panStart.current.py;
      if (Math.hypot(dx, dy) > 3) moved.current = true;
      setZoom(scaleRef.current, { x: panStart.current.x + dx, y: panStart.current.y + dy });
    }
  };

  const endPointer = (e: PointerEvent<HTMLDivElement>) => {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size < 2) pinchStart.current = null;
    if (pointers.current.size === 0) {
      const start = panStart.current;
      panStart.current = null;
      if (!moved.current && start) {
        const now = Date.now();
        if (now - lastTap.current < 280) {
          lastTap.current = 0;
          const next = scaleRef.current > 1.05 ? PROOF_ZOOM_MIN : PROOF_ZOOM_DOUBLE;
          setZoom(next, { x: 0, y: 0 });
        } else {
          lastTap.current = now;
        }
      }
    } else if (pointers.current.size === 1) {
      const only = [...pointers.current.values()][0];
      panStart.current = { x: panRef.current.x, y: panRef.current.y, px: only.x, py: only.y };
    }
  };

  const node = (
    <div className="proof-lb" role="dialog" aria-modal="true" aria-label={alt} data-testid="proof-viewer">
      <div className="proof-lb-bar">
        <p className="proof-lb-title">{t("proof.screenshot")}</p>
        <CloseButton
          onClick={() => {
            haptic.tap();
            onClose();
          }}
          label={t("proof.closeViewer")}
        />
      </div>
      <div
        ref={stageRef}
        className="proof-lb-stage"
        data-scale={scaleLabel.toFixed(2)}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endPointer}
        onPointerCancel={endPointer}
      >
        <img ref={imgRef} src={src} alt={alt} className="proof-lb-img" draggable={false} />
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(node, document.body) : node;
}
