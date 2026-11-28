"use client";

import { useEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";

/** The product in one picture: two made-up documents that disagree. The foundation schedule says 3,000 psf; the soils report says 2,500. A blue box lands on each number, a trace joins them, and the
 * finding appears with the three choices a person has. It plays once when it scrolls into view and reads fully with no script (the boxes and the trace are CSS). */
const SCHEDULE = [["F1", "4'-0\" SQ", "2,000 psf"], ["F2", "5'-0\" SQ", "3,000 psf"], ["F3", "3'-6\" SQ", "2,000 psf"]] as const;
const REPORT = ["Site class B", "Allowable bearing 2,500 psf", "Seismic design category D"] as const;
const CHOICES = ["confirm", "edit", "dismiss"] as const;

export default function Mismatch() {
  const ref = useRef<HTMLElement>(null);
  const [on, setOn] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") { setOn(true); return; }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setOn(true); io.disconnect(); } }, { threshold: 0.35 });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  return (
    <figure className="mm" ref={ref} data-on={on} aria-label={t("welcome.mm.aria")}>
      <div className="mm__doc mm__doc--a">
        <p className="mm__label">{t("welcome.mm.a.label")}</p>
        <table className="mm__table">
          <thead><tr>{[t("welcome.mm.col.mark"), t("welcome.mm.col.size"), t("welcome.mm.col.bearing")].map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>
            {SCHEDULE.map(([m, s, b]) => (
              <tr key={m}><td>{m}</td><td>{s}</td><td>{m === "F2" ? <span className="mm__hit">{b}</span> : b}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mm__trace">
        <p className="mm__finding">{t("welcome.hero.note1")}</p>
        <ul className="mm__choices">{CHOICES.map((c) => <li key={c} className="tag tag--text">{t(`welcome.art.${c}` as "welcome.art.confirm")}</li>)}</ul>
      </div>

      <div className="mm__doc mm__doc--b">
        <p className="mm__label">{t("welcome.mm.b.label")}</p>
        <ul className="mm__lines">
          {REPORT.map((l, i) => <li key={l}>{i === 1 ? <span className="mm__hit">{l}</span> : l}</li>)}
        </ul>
      </div>

      <figcaption className="mm__cap">{t("welcome.mm.synthetic")}</figcaption>
    </figure>
  );
}
