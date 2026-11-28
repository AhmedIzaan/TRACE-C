"use client";

import { useRef, useState } from "react";
import { CountyBadge } from "@/components/brand/Mark";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** Three made-up counties, one setup each: its name and colour on the bar, its permit types, record numbers, due days and adopted code. Switching shows that each county runs its own.
 * The colours are the counties' own (data), not the platform's: the platform's blue never stands in for a county. */
// The colours below are the made-up counties' own brand colours: data (the product lets each county set one), not platform tokens. They appear only on the swatch and the bar rule, never on text or controls.
const COUNTIES = [
  { id: "cty1", color: "#b4452a" },
  { id: "cty2", color: "#1f6f4a" },
  { id: "cty3", color: "#6b3f7f" },
] as const;

const k = (key: string) => t(key as MessageKey);

export default function CountyDemo() {
  const [at, setAt] = useState(0);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const c = COUNTIES[at];
  const name = k(`welcome.${c.id}.name`);

  function key(e: React.KeyboardEvent, i: number) {
    const to = e.key === "ArrowRight" ? (i + 1) % COUNTIES.length : e.key === "ArrowLeft" ? (i + COUNTIES.length - 1) % COUNTIES.length : e.key === "Home" ? 0 : e.key === "End" ? COUNTIES.length - 1 : null;
    if (to === null) return;
    e.preventDefault();
    setAt(to);
    tabs.current[to]?.focus();
  }

  return (
    <div className="cdm">
      <div className="cdm__tabs" role="tablist" aria-label={t("welcome.cty.label")}>
        {COUNTIES.map((x, i) => (
          <button key={x.id} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`cdm-tab-${i}`} aria-selected={at === i} aria-controls="cdm-panel" tabIndex={at === i ? 0 : -1}
            className="cdm__tab" onClick={() => setAt(i)} onKeyDown={(e) => key(e, i)}>
            <span className="cdm__swatch" style={{ background: x.color }} aria-hidden />{k(`welcome.${x.id}.name`)}
          </button>
        ))}
        <span className="cdm__note helper">{t("welcome.cty.note")}</span>
      </div>

      <div className="cdm__frame" role="tabpanel" tabIndex={0} id="cdm-panel" aria-labelledby={`cdm-tab-${at}`}>
        <div className="cdm__bar" style={{ borderBottomColor: c.color }}>
          <CountyBadge name={name} size={32} />
          <span className="cdm__name">{name}</span>
          <span className="cdm__look">{t("welcome.k1.text")}</span>
        </div>
        <div className="cdm__body" key={c.id}>
          <dl className="cdm__facts">
            <div><dt>{t("welcome.k2.title")}</dt><dd>{k(`welcome.${c.id}.types`)}</dd><dd className="cdm__cap">{t("welcome.k2.text")}</dd></div>
            <div><dt>{t("welcome.cty.number")}</dt><dd className="mono">{k(`welcome.${c.id}.number`)}</dd><dd className="cdm__cap">{t("welcome.k3.text")}</dd></div>
            <div><dt>{t("welcome.cty.due")}</dt><dd>{k(`welcome.${c.id}.due`)}</dd></div>
            <div><dt>{t("welcome.cty.code")}</dt><dd>{k(`welcome.${c.id}.code`)}</dd><dd className="cdm__cap">{t("welcome.k4.text")}</dd></div>
          </dl>
        </div>
      </div>
    </div>
  );
}
