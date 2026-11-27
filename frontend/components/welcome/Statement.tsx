"use client";

import { useEffect, useRef } from "react";
import { t } from "@/lib/i18n";

/** One large sentence whose words darken one by one as the section scrolls through the middle of the screen. All the words are readable from the start (the pale colour passes large-text contrast); the
 * scroll only deepens them. With reduced motion every word is simply dark. */
export default function Statement() {
  const box = useRef<HTMLParagraphElement>(null);
  const words = t("welcome.statement.text").split(" ");

  useEffect(() => {
    const el = box.current;
    const main = document.querySelector<HTMLElement>("main.app-body");
    if (!el || !main) return;
    const spans = Array.from(el.querySelectorAll<HTMLElement>("[data-w]"));
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { spans.forEach((s) => s.setAttribute("data-on", "true")); return; }
    let raf = 0;
    const update = () => {
      raf = 0;
      const r = el.getBoundingClientRect();
      const vh = window.innerHeight;
      const p = Math.min(1, Math.max(0, (vh * 0.85 - r.top) / (vh * 0.55 + r.height * 0.4)));
      const upto = p * spans.length;
      spans.forEach((s, i) => s.setAttribute("data-on", String(i < upto)));
    };
    const on = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    main.addEventListener("scroll", on, { passive: true });
    window.addEventListener("resize", on);
    return () => { main.removeEventListener("scroll", on); window.removeEventListener("resize", on); cancelAnimationFrame(raf); };
  }, []);

  return (
    <p ref={box} className="st">
      <span className="sr-only">{t("welcome.statement.text")}</span>
      {words.map((w, i) => <span key={i} data-w data-on="false" aria-hidden>{w} </span>)}
    </p>
  );
}
