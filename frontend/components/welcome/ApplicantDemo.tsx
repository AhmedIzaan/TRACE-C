"use client";

import { Checkmark } from "@carbon/icons-react";
import { useEffect, useRef, useState } from "react";
import JourneyStrip from "@/components/JourneyStrip";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import CropThumb from "./CropThumb";

/** A working sample of the applicant's application page: where it stands, the corrections with the place shown, an answer for each, and a resubmit that hands the turn back to the county.
 * Everything in it is made up for the page and says so. */
const ITEMS = [{ f: "f1", crop: "schedule" }, { f: "f2", crop: "callout" }] as const;

export default function ApplicantDemo() {
  const [answered, setAnswered] = useState<boolean[]>(() => ITEMS.map(() => false));
  const [sent, setSent] = useState(false);
  const [focus, setFocus] = useState<string | null>(null);        // what to focus after a button unmounts, so keyboard focus is never dropped
  const refs = useRef<Record<string, HTMLElement | null>>({});
  const count = answered.filter(Boolean).length;

  useEffect(() => {
    if (focus) { refs.current[focus]?.focus(); setFocus(null); }
  }, [focus]);

  const answer = (i: number) => { setAnswered((a) => a.map((x, k) => (k === i ? true : x))); setFocus(`a${i}`); };
  const send = () => { setSent(true); setFocus("status"); };
  const reset = () => { setAnswered(ITEMS.map(() => false)); setSent(false); setFocus("status"); };

  return (
    <section className="adm" aria-labelledby="adm-title">
      <header className="adm__bar">
        <h3 id="adm-title" className="adm__title">{t("welcome.app.frame")}</h3>
        <span className="adm__synthetic">{t("welcome.applicants.synthetic")}</span>
        <span className={`adm__turn${sent ? "" : " apphead__turn--you"}`}>{sent ? t("welcome.app.turn.county") : t("welcome.app.turn.you")}</span>
      </header>

      <div className="adm__body">
        <div className="adm__facts">
          <span className="mono">{t("welcome.letter.record")}</span>
          <span>{t("welcome.app.permit")}</span>
        </div>
        <JourneyStrip state={sent ? "resubmitted" : "corrections_sent"} turn={sent ? "county" : "applicant"} />

        <p className="adm__status" role="status" aria-live="polite" tabIndex={-1} ref={(el) => { refs.current.status = el; }}>
          {sent ? t("welcome.app.sent") : count === ITEMS.length ? t("welcome.app.done") : t("welcome.app.left", { n: count, total: ITEMS.length })}
        </p>

        <ol className="adm__items">
          {ITEMS.map(({ f, crop }, i) => (
            <li key={f} className="adm__item" data-done={answered[i]}>
              <CropThumb kind={crop} decorative small />
              <div className="adm__text">
                <p>{t(`welcome.${f}.text` as MessageKey)}</p>
                <p className="mono helper">{t("welcome.f.where")}</p>
                {answered[i]
                  ? <p className="adm__answer" tabIndex={-1} ref={(el) => { refs.current[`a${i}`] = el; }}><Checkmark size={16} aria-hidden /><span><strong>{t("welcome.app.answered")}.</strong> {t(`welcome.app.answer.${f}` as MessageKey)}</span></p>
                  : <button type="button" className="btn btn--tertiary btn--sm adm__btn" disabled={sent} onClick={() => answer(i)}>{t("welcome.app.answer")}</button>}
              </div>
            </li>
          ))}
        </ol>

        <div className="adm__foot">
          {sent
            ? <button type="button" className="btn btn--tertiary btn--sm" onClick={reset}>{t("welcome.app.restart")}</button>
            : <button type="button" className="btn btn--secondary" onClick={send}>{t("welcome.app.resubmit")}</button>}
        </div>
      </div>
    </section>
  );
}
