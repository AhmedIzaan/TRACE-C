"use client";

import { useEffect, useRef, useState } from "react";
import { api, type Box, type PageRow } from "@/lib/api";

const W = 168;
const H = 104;

/** The place a finding points at, cut from the page image: the boxed region with room round it, the box drawn on it. Without a box, the whole page. The page image is fetched only when the
 * thumbnail scrolls into view, and every thumbnail of one page shares one cached image. Decorative: the finding's sentence and "Where" say the same in words. */
export default function EvidenceThumb({ page, box, label, width = W, height = H }: { page: PageRow | undefined; box?: Box | null; label?: string; width?: number; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    const io = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { setSeen(true); io.disconnect(); } }, { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, [seen]);
  if (!page) return <div className="thumb thumb--none" style={{ width, height }} aria-hidden />;

  // The region to show, in page points: the box plus room, grown to the thumbnail's shape, kept inside the page.
  const [x0, y0, x1, y1] = box ?? [0, 0, page.width, page.height];
  const pad = box ? Math.max(x1 - x0, y1 - y0) * 0.6 + 36 : 0;
  let rx0 = Math.max(0, x0 - pad), ry0 = Math.max(0, y0 - pad), rx1 = Math.min(page.width, x1 + pad), ry1 = Math.min(page.height, y1 + pad);
  const aspect = width / height;
  let rw = rx1 - rx0, rh = ry1 - ry0;
  if (rw / rh < aspect) { const need = rh * aspect - rw; rx0 = Math.max(0, rx0 - need / 2); rx1 = Math.min(page.width, rx1 + need / 2); }
  else { const need = rw / aspect - rh; ry0 = Math.max(0, ry0 - need / 2); ry1 = Math.min(page.height, ry1 + need / 2); }
  rw = rx1 - rx0; rh = ry1 - ry0;
  const sx = width / rw, sy = height / rh;
  const style = seen ? {
    width, height, backgroundImage: `url(${api.previewUrl(page.id)})`, backgroundRepeat: "no-repeat" as const,
    backgroundSize: `${page.width * sx}px ${page.height * sy}px`, backgroundPosition: `${-rx0 * sx}px ${-ry0 * sy}px`,
  } : { width, height };
  return (
    <div ref={ref} className="thumb" style={style} role="img" aria-label={label} aria-hidden={label ? undefined : true}>
      {box && (
        <span className="thumb__box" style={{ left: `${((x0 - rx0) / rw) * 100}%`, top: `${((y0 - ry0) / rh) * 100}%`, width: `${((x1 - x0) / rw) * 100}%`, height: `${((y1 - y0) / rh) * 100}%` }} />
      )}
    </div>
  );
}
