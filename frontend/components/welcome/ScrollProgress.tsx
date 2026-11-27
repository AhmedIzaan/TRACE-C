"use client";

import { useEffect, useRef } from "react";

/** A thin line under the bar that fills as the page is read: where you are on the page, in blue. */
export default function ScrollProgress() {
  const bar = useRef<HTMLElement>(null);
  useEffect(() => {
    const main = document.querySelector<HTMLElement>("main.app-body");
    if (!main) return;
    const on = () => {
      const max = main.scrollHeight - main.clientHeight;
      if (bar.current) bar.current.style.transform = `scaleX(${max > 0 ? Math.min(1, main.scrollTop / max) : 0})`;
    };
    on();
    main.addEventListener("scroll", on, { passive: true });
    return () => main.removeEventListener("scroll", on);
  }, []);
  return <div className="wl-progress" aria-hidden><i ref={bar} /></div>;
}
