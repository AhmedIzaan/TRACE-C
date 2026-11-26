"use client";

import { Checkmark, Close, Edit } from "@carbon/icons-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import CropThumb from "./CropThumb";
import SheetArt, { TARGETS, VB } from "./SheetArt";

/** The landing page's first proof: the product working. Three synthetic findings on the left, a synthetic drawing sheet on the right. Selecting a finding draws a straight trace from its row
 * to the place on the sheet and lands the blue box there; confirming, editing or dismissing ticks the checking bar; when all three are decided the corrections letter is ready. The first finding
 * selects itself after a moment so the first screen already shows the idea; any touch of the page stops that. Reduced motion shows every state without the travel. */
type Decision = "confirmed" | "edited" | "dismissed";
const FINDINGS = ["f1", "f2", "f3"] as const;
const TOTAL = FINDINGS.length;
const CROPS = ["schedule", "callout", "seal"] as const;
const WIDE = 980;                       // the list and the sheet sit side by side from here; below it the sheet leads and there is no trace line

type Line = { x1: number; y1: number; x2: number; y2: number };

const ICON: Record<Decision, typeof Checkmark> = { confirmed: Checkmark, edited: Edit, dismissed: Close };

export default function ReviewDesk() {
  const [sel, setSel] = useState<number | null>(null);
  const [decided, setDecided] = useState<(Decision | null)[]>(() => FINDINGS.map(() => null));
  const [line, setLine] = useState<Line | null>(null);
  const [pulse, setPulse] = useState(0);                    // restarts the trace's drawing when the selection changes
  const touched = useRef(false);
  const body = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const rows = useRef<(HTMLLIElement | null)[]>([]);

  const left = decided.filter((d) => d === null).length;
  const done = left === 0;

  useEffect(() => {
    const id = window.setTimeout(() => { if (!touched.current) { setSel(0); setPulse((p) => p + 1); } }, 1000);
    return () => window.clearTimeout(id);
  }, []);

  const measure = useCallback(() => {
    const b = body.current, s = sheet.current;
    const row = sel === null ? null : rows.current[sel];
    if (!b || !s || !row || sel === null || window.innerWidth < WIDE) { setLine(null); return; }
    const bb = b.getBoundingClientRect(), sb = s.getBoundingClientRect(), rb = row.getBoundingClientRect();
    const target = TARGETS[sel];
    setLine({
      x1: rb.right - bb.left, y1: rb.top - bb.top + 34,
      x2: sb.left - bb.left + (target.x / VB.w) * sb.width, y2: sb.top - bb.top + ((target.y + target.h / 2) / VB.h) * sb.height,
    });
  }, [sel]);

  useLayoutEffect(() => { measure(); }, [measure, decided]);
  useEffect(() => {
    const b = body.current;
    if (!b || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(b);
    return () => ro.disconnect();
  }, [measure]);

  function pick(i: number) {
    touched.current = true;
    setSel(i);
    setPulse((p) => p + 1);
  }
  function decide(i: number, d: Decision) {
    touched.current = true;
    const next = decided.map((x, k) => (k === i ? d : x));
    setDecided(next);
    const open = [...FINDINGS.keys()].map((k) => (i + 1 + k) % TOTAL).find((k) => next[k] === null);
    if (open === undefined) setSel(null); else { setSel(open); setPulse((p) => p + 1); }
  }
  function restart() {
    touched.current = true;
    setDecided(FINDINGS.map(() => null));
    setSel(0);
    setPulse((p) => p + 1);
  }

  const sent = decided.filter((d) => d === "confirmed" || d === "edited").length;
  const box = TARGETS[sel ?? 0];
  const pct = (n: number, of: number) => `${(n / of) * 100}%`;

  return (
    <section className="desk" aria-labelledby="desk-title">
      <header className="desk__bar">
        <h2 id="desk-title" className="desk__title">{t("welcome.desk.title")}</h2>
        <span className="desk__synthetic">{t("welcome.desk.synthetic")}</span>
        <div className="desk__progress">
          <span className="desk__cells" aria-hidden style={{ ["--n" as string]: TOTAL }}>
            {decided.map((d, i) => <i key={i} data-on={d !== null} />)}
          </span>
          <span className="desk__count" aria-live="polite" role="status">{done ? t("welcome.desk.all", { total: TOTAL }) : t("welcome.desk.left", { n: left, total: TOTAL })}</span>
        </div>
      </header>

      <div className="desk__body" ref={body}>
        <div className="desk__list">
          <p className="desk__hint" hidden={done}>{t("welcome.desk.hint")}</p>
          {done && (
            <div className="desk__letter">
              <div className="desk__letter-body">
                <h3 className="desk__letter-title">{t("welcome.desk.letter.title")}</h3>
                <p>{t("welcome.desk.letter.text", { sent, dropped: TOTAL - sent })}</p>
                <button type="button" className="btn btn--tertiary btn--sm" onClick={restart}>{t("welcome.desk.restart")}</button>
              </div>
            </div>
          )}
          <ol className="desk__items" aria-label={t("welcome.desk.findings")}>
            {FINDINGS.map((f, i) => {
              const d = decided[i];
              const on = sel === i;
              const Icon = d ? ICON[d] : null;
              return (
                <li key={f} ref={(el) => { rows.current[i] = el; }} className="desk__item" data-selected={on} data-decision={d ?? undefined}>
                  <button type="button" className="desk__pick" aria-current={on ? "true" : undefined} onClick={() => pick(i)}>
                    <span className="desk__check">{t(`welcome.${f}.check` as MessageKey)}</span>
                    <span className="desk__text">{t(`welcome.${f}.${d === "edited" ? "edited" : "text"}` as MessageKey)}</span>
                    <span className="desk__meta">
                      <span className="mono">{t("welcome.f.where")}</span>
                      {d && Icon && <span className="desk__status"><Icon size={16} aria-hidden />{t(`welcome.desk.status.${d}` as MessageKey)}</span>}
                    </span>
                    {d === "edited" && <span className="desk__note">{t("welcome.desk.edited")}</span>}
                  </button>
                  {on && (
                    <div className="desk__acts" role="group" aria-label={t(`welcome.${f}.check` as MessageKey)}>
                      <button type="button" className="btn btn--secondary btn--sm" aria-pressed={d === "confirmed"} onClick={() => decide(i, "confirmed")}>{t("welcome.desk.confirm")} <Checkmark size={16} aria-hidden /></button>
                      <button type="button" className="btn btn--tertiary btn--sm" aria-pressed={d === "edited"} onClick={() => decide(i, "edited")}>{t("welcome.desk.edit")} <Edit size={16} aria-hidden /></button>
                      <button type="button" className="btn btn--ghost btn--sm" aria-pressed={d === "dismissed"} onClick={() => decide(i, "dismissed")}>{t("welcome.desk.dismiss")}</button>
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </div>

        <figure className="desk__stage" data-done={done} aria-label={done ? t("welcome.letter.title") : t("welcome.desk.sheet")}>
          {done ? (
            <div className="letter">
              <div className="letter__head">
                <span className="letter__county">{t("welcome.letter.county")}</span>
                <span className="mono">{t("welcome.letter.record")}</span>
              </div>
              <h3 className="letter__title">{t("welcome.letter.title")}</h3>
              <p className="letter__intro">{t("welcome.letter.intro")}</p>
              {sent === 0 ? <p className="letter__intro">{t("welcome.letter.empty")}</p> : (
                <ol className="letter__items">
                  {FINDINGS.map((f, i) => decided[i] !== "dismissed" && (
                    <li key={f} className="letter__item">
                      <CropThumb kind={CROPS[i]} />
                      <div>
                        <p>{t(`welcome.${f}.${decided[i] === "edited" ? "edited" : "text"}` as MessageKey)}</p>
                        <p className="mono helper">{t("welcome.f.where")}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              )}
              <div className="letter__foot"><span className="helper">{t("welcome.letter.synthetic")}</span><span className="mono helper">{t("welcome.letter.page")}</span></div>
            </div>
          ) : (
            <div className="desk__sheet" ref={sheet}>
              <SheetArt />
              <span className="desk__box" data-on={sel !== null} aria-hidden
                style={{ left: pct(box.x, VB.w), top: pct(box.y, VB.h), width: pct(box.w, VB.w), height: pct(box.h, VB.h) }} />
            </div>
          )}
        </figure>

        {line && sel !== null && (
          <svg className="desk__trace" aria-hidden focusable="false">
            <path key={pulse} className="desk__trace-line" pathLength={1} d={`M${line.x1} ${line.y1}L${line.x2} ${line.y2}`} />
            <rect className="desk__trace-dot" x={line.x1 - 4} y={line.y1 - 4} width="8" height="8" />
          </svg>
        )}
      </div>
    </section>
  );
}
