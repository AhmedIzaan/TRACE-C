"use client";

import { useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import SheetArt, { TARGETS, VB } from "./SheetArt";

/** Today against the same set with TRACE-C. One stage, two layers: the pile of sheets underneath, the short list with its boxes on top, revealed from the handle to the right. The slider is a real
 * range input laid over the stage, so it works by drag, touch and keyboard. Both pictures are made up for the page. */
const NOTES = ["hero.note1", "hero.note2", "hero.note3"] as const;
const PILE = [[4, 8, -6], [16, 14, 4], [8, 30, -2], [22, 38, 7]] as const;
const pct = (n: number, of: number) => `${(n / of) * 100}%`;

export default function CompareSlider() {
  const [v, setV] = useState(38);
  return (
    <div className="cmp" style={{ ["--v" as string]: `${v}%` }}>
      <div className="cmp__pane cmp__pane--today" aria-hidden>
        <p className="cmp__tag">{t("welcome.cmp.today")}</p>
        <div className="cmp__pile">
          {PILE.map(([l, tp, r], i) => (
            <span key={i} className="cmp__sheet" style={{ left: `${l}%`, top: `${tp}%`, transform: `rotate(${r}deg)` }}><SheetArt /><i className="cmp__mark" style={{ left: `${20 + i * 14}%`, top: `${30 + (i % 2) * 22}%` }} /></span>
          ))}
        </div>
        <p className="cmp__text">{t("welcome.cmp.today.text")}</p>
      </div>

      <div className="cmp__pane cmp__pane--with" aria-hidden style={{ clipPath: `inset(0 0 0 ${v}%)` }}>
        <p className="cmp__tag cmp__tag--with">{t("welcome.cmp.with")}</p>
        <div className="cmp__one">
          <div className="cmp__big"><SheetArt />
            {TARGETS.map((b, i) => <span key={i} className="cmp__box" style={{ left: pct(b.x, VB.w), top: pct(b.y, VB.h), width: pct(b.w, VB.w), height: pct(b.h, VB.h) }} />)}
          </div>
          <ul className="cmp__list">{NOTES.map((n) => <li key={n}>{t(`welcome.${n}` as MessageKey)}</li>)}</ul>
        </div>
        <p className="cmp__text">{t("welcome.cmp.with.text")}</p>
      </div>

      <p className="sr-only">{t("welcome.cmp.today.text")} {t("welcome.cmp.with.text")} {NOTES.map((n) => t(`welcome.${n}` as MessageKey)).join(" ")}</p>
      <span className="cmp__handle" aria-hidden><i /></span>
      <input className="cmp__range" type="range" min={0} max={100} step={2} value={v} onChange={(e) => setV(Number(e.target.value))} aria-label={t("welcome.cmp.label")} aria-valuetext={t("welcome.cmp.value", { n: v })} />
    </div>
  );
}
