"use client";

import { ArrowRight } from "@carbon/icons-react";
import { useId, useState } from "react";
import { t } from "@/lib/i18n";

/** "What is re-reading costing you?": the visitor's own numbers in, their own estimate out. Nothing here is our result: the starting values are examples, the saving is the visitor's guess, and the page
 * says we have not measured TRACE-C's effect yet. A pilot would. */
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Number.isFinite(n) ? n : lo));
const fmt = (n: number) => new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(Math.round(n));

export default function Estimator({ href, label }: { href: string; label: string }) {
  const id = useId();
  const [reviews, setReviews] = useState(40);
  const [hours, setHours] = useState(6);
  const [share, setShare] = useState(30);
  const [guess, setGuess] = useState(25);

  const spent = clamp(reviews, 0, 5000) * clamp(hours, 0, 200) * (share / 100);
  const back = spent * (guess / 100);
  const days = back / 8;

  const num = (key: "reviews" | "hours", value: number, set: (n: number) => void, max: number) => (
    <div className="field">
      <label className="field__label" htmlFor={`${id}-${key}`}>{t(`welcome.est.${key}`)}</label>
      <input id={`${id}-${key}`} className="input" type="number" inputMode="numeric" min={0} max={max} value={Number.isFinite(value) ? value : ""} onChange={(e) => set(e.target.value === "" ? 0 : Number(e.target.value))} />
    </div>
  );
  const range = (key: "share" | "guess", value: number, set: (n: number) => void) => (
    <div className="field">
      <label className="field__label" htmlFor={`${id}-${key}`}>{t(`welcome.est.${key}`)}</label>
      <div className="est__range">
        <input id={`${id}-${key}`} type="range" min={0} max={100} step={5} value={value} onChange={(e) => set(Number(e.target.value))} />
        <output className="est__out" htmlFor={`${id}-${key}`}>{value}%</output>
      </div>
    </div>
  );

  return (
    <div className="est">
      <div className="est__inputs">
        {num("reviews", reviews, setReviews, 5000)}
        {num("hours", hours, setHours, 200)}
        {range("share", share, setShare)}
        {range("guess", guess, setGuess)}
        <p className="helper est__note">{t("welcome.est.note")}</p>
      </div>
      <div className="est__result" role="status" aria-live="polite">
        <p className="est__line">{t("welcome.est.spent")}</p>
        <p className="est__big">{fmt(spent)}<span>{t("welcome.est.unit")}</span></p>
        <p className="est__line">{t("welcome.est.back", { pct: guess })}</p>
        <p className="est__big est__big--back">{fmt(back)}<span>{t("welcome.est.unit")}</span></p>
        <p className="est__days">{t("welcome.est.days", { d: days < 10 ? days.toFixed(1) : fmt(days) })}</p>
        <p className="est__honest">{t("welcome.est.honest")}</p>
        <a href={href} className="btn btn--secondary est__cta">{label} <ArrowRight size={16} aria-hidden /></a>
      </div>
    </div>
  );
}
