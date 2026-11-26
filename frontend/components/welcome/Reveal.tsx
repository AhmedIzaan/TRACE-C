"use client";

import { useEffect } from "react";

/** Rises each marked element once as it enters the screen. Content is visible by default: only elements still below the fold when the page loads are hidden, and they are shown again as they
 * arrive (or at once with reduced motion). Put `data-reveal` on an element; `data-reveal-delay="120"` staggers siblings. */
export default function Reveal() {
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const els = Array.from(document.querySelectorAll<HTMLElement>("[data-reveal]")).filter((el) => el.getBoundingClientRect().top > window.innerHeight * 0.9);
    if (!els.length) return;
    els.forEach((el) => { el.dataset.r = "pre"; });
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (!e.isIntersecting) continue;
        const el = e.target as HTMLElement;
        el.style.transitionDelay = `${el.dataset.revealDelay ?? 0}ms`;
        el.dataset.r = "in";
        io.unobserve(el);
      }
    }, { threshold: 0.12 });
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);
  return null;
}
