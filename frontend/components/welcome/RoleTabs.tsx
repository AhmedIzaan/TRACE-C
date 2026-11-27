"use client";

import { useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** Who it is for: three roles, each with a short list and a stock photograph. The photos stack and cross-fade inside the tinted panel. The photos are stock and are never
 * presented as customers (the alt text and a credit line say so). Photos live in /public/welcome with their sources in SOURCES.md. */
const ROLES = [
  { id: "official", photo: "/welcome/site-plans.jpg", w: 1400, h: 933, tone: "blue", pos: "50% 30%" },
  { id: "reviewer", photo: "/welcome/women-window.jpg", w: 1400, h: 933, tone: "green", pos: "50% 38%" },
  { id: "applicant", photo: "/welcome/site-pointing.jpg", w: 1400, h: 1050, tone: "purple", pos: "50% 55%" },
] as const;

const k = (key: string) => t(key as MessageKey);

export default function RoleTabs() {
  const [at, setAt] = useState(0);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const role = ROLES[at];

  function key(e: React.KeyboardEvent, i: number) {
    const to = e.key === "ArrowRight" ? (i + 1) % ROLES.length : e.key === "ArrowLeft" ? (i + ROLES.length - 1) % ROLES.length : e.key === "Home" ? 0 : e.key === "End" ? ROLES.length - 1 : null;
    if (to === null) return;
    e.preventDefault();
    setAt(to);
    tabs.current[to]?.focus();
  }

  return (
    <div className="rt">
      <div className="rt__tabs" role="tablist" aria-label={t("welcome.people.aria")}>
        {ROLES.map((r, i) => (
          <button key={r.id} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`rt-tab-${i}`} aria-selected={at === i} aria-controls="rt-panel" tabIndex={at === i ? 0 : -1}
            className="rt__tab" data-tone={r.tone} onClick={() => setAt(i)} onKeyDown={(e) => key(e, i)}>{k(`welcome.people.${r.id}.tab`)}</button>
        ))}
      </div>
      <div className="rt__panel" role="tabpanel" id="rt-panel" tabIndex={0} aria-labelledby={`rt-tab-${at}`} data-tone={role.tone}>
        <div className="rt__text" key={role.id}>
          <h3 className="wl-h3 rt__head">{k(`welcome.people.${role.id}.head`)}</h3>
          <ul className="wl-ticks">{[1, 2, 3].map((n) => <li key={n}>{k(`welcome.people.${role.id}.${n}`)}</li>)}</ul>
        </div>
        <div className="rt__photo">
          <div className="rt__frame">
            {ROLES.map((r, i) => (
              // eslint-disable-next-line @next/next/no-img-element
              <img key={r.id} src={r.photo} width={r.w} height={r.h} alt={at === i ? k(`welcome.people.${r.id}.alt`) : ""} aria-hidden={at !== i} loading={i === 0 ? "eager" : "lazy"} decoding="async"
                data-on={at === i} style={{ objectPosition: r.pos }} />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
