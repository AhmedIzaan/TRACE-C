"use client";

import { useEffect, useRef, useState } from "react";

/** A counted figure that rolls into place like an odometer when it scrolls into view: each digit is a column of 0 to 9 that slides to its value. The server renders the final digits, so the number reads
 * correctly with no script or with reduced motion; the screen-reader text is the plain number. */
export default function Odometer({ to }: { to: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [rolled, setRolled] = useState(true);
  const digits = String(to).split("").map(Number);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    setRolled(false);
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      window.setTimeout(() => setRolled(true), 80);
    }, { threshold: 0.5 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <span ref={ref} className="od" data-rolled={rolled}>
      <span className="sr-only">{to}</span>
      {digits.map((d, i) => (
        <span key={i} className="od__slot" aria-hidden>
          <span className="od__col" style={{ ["--d" as string]: d, ["--i" as string]: i }}>
            {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => <span key={n}>{n}</span>)}
          </span>
        </span>
      ))}
    </span>
  );
}
