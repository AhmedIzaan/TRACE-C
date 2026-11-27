"use client";

import { Checkmark } from "@carbon/icons-react";
import { useRef, useState } from "react";
import Illustration from "@/components/brand/Illustration";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** The whole path as vertical tabs and one dark panel: pick a step on the left, see what it gives the county on the right (a sentence, three short points and a small drawn sample). Keyboard: arrows,
 * Home and End. The samples are made up for the page and say so. */
const STEPS = [1, 2, 3, 4, 5, 6] as const;
const k = (key: string) => t(key as MessageKey);

function Visual({ n }: { n: number }) {
  if (n === 1) return <div className="scv scv--center"><Illustration scene="sheets" width={170} /></div>;
  if (n === 2) return (
    <ul className="scv scv--rows">
      {["hero.note1", "hero.note2", "hero.note3"].map((x) => <li key={x}><i />{k(`welcome.${x}`)}</li>)}
    </ul>
  );
  if (n === 3) return (
    <div className="scv scv--letter">
      <p className="scv__head"><b>{t("welcome.letter.county")}</b><span className="mono">{t("welcome.letter.record")}</span></p>
      <p className="scv__title">{t("welcome.monday.letter")}</p>
      <p>{t("welcome.hero.note1")}</p>
      <p>{t("welcome.hero.note2")}</p>
    </div>
  );
  if (n === 4) return (
    <ul className="scv scv--queue">
      {[["BLD-2025-00042", "red", "overdue"], ["BLD-2025-00045", "yellow", "today"], ["BLD-2025-00047", "gray", "soon"]].map(([id, tone, when]) => (
        <li key={id}><span className="mono">{id}</span><span className={`tag tag--${tone}`}>{k(`welcome.bento.queue.${when}`)}</span></li>
      ))}
    </ul>
  );
  if (n === 5) return <div className="scv scv--center"><Illustration scene="approved" width={170} /></div>;
  return (
    <ul className="scv scv--bars">
      {[["1", 78], ["2", 46], ["3", 30]].map(([i, w]) => <li key={i} style={{ ["--w" as string]: `${w}%` }}><span>{k(`welcome.bento.reports.${i}`)}</span><i /></li>)}
    </ul>
  );
}

export default function Showcase() {
  const [at, setAt] = useState(1);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  function key(e: React.KeyboardEvent, n: number) {
    const to = e.key === "ArrowDown" || e.key === "ArrowRight" ? (n % STEPS.length) + 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? ((n + STEPS.length - 2) % STEPS.length) + 1 : e.key === "Home" ? 1 : e.key === "End" ? STEPS.length : null;
    if (to === null) return;
    e.preventDefault();
    setAt(to);
    tabs.current[to - 1]?.focus();
  }

  return (
    <div className="sc">
      <div className="sc__tabs" role="tablist" aria-label={t("welcome.sc.aria")} aria-orientation="vertical">
        {STEPS.map((n) => (
          <button key={n} ref={(el) => { tabs.current[n - 1] = el; }} type="button" role="tab" id={`sc-tab-${n}`} aria-selected={at === n} aria-controls="sc-panel" tabIndex={at === n ? 0 : -1}
            className="sc__tab" onClick={() => setAt(n)} onKeyDown={(e) => key(e, n)}><span className="sc__num mono" aria-hidden>{n}</span>{k(`welcome.sc.${n}.tab`)}</button>
        ))}
      </div>
      <div className="sc__panel" role="tabpanel" id="sc-panel" tabIndex={0} aria-labelledby={`sc-tab-${at}`}>
        <div className="sc__body" key={at}>
          <div className="sc__copy">
            <h3 className="sc__h">{k(`welcome.sc.${at}.tab`)}</h3>
            <p>{k(`welcome.sc.${at}.text`)}</p>
            <ul className="sc__chips">{[1, 2, 3].map((c) => <li key={c}><Checkmark size={16} aria-hidden />{k(`welcome.sc.${at}.c${c}`)}</li>)}</ul>
          </div>
          <div className="sc__vis"><Visual n={at} /></div>
        </div>
        <p className="sc__note">{t("welcome.sc.synthetic")}</p>
      </div>
    </div>
  );
}
