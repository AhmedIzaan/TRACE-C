"use client";

import { useEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** Three steps on a line that fills as each one scrolls into view: look around, tell us, measure. The text is always there; only the line and the numbered squares light up. */
const STEPS = [1, 2, 3] as const;

export default function PilotSteps() {
  const [lit, setLit] = useState(1);
  const refs = useRef<(HTMLLIElement | null)[]>([]);
  useEffect(() => {
    const els = refs.current.filter(Boolean) as HTMLLIElement[];
    if (!els.length || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) setLit((l) => Math.max(l, Number((e.target as HTMLElement).dataset.n)));
    }, { rootMargin: "0px 0px -30% 0px", threshold: 0.3 });
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  return (
    <ol className="ps" style={{ ["--fill" as string]: (lit - 1) / (STEPS.length - 1) }}>
      {STEPS.map((n) => (
        <li key={n} ref={(el) => { refs.current[n - 1] = el; }} data-n={n} data-lit={lit >= n} className="ps__step">
          <span className="ps__node mono" aria-hidden>{n}</span>
          <h3 className="wl-h4">{t(`welcome.start.${n}.title` as MessageKey)}</h3>
          <p>{t(`welcome.start.${n}.text` as MessageKey)}</p>
        </li>
      ))}
    </ol>
  );
}
