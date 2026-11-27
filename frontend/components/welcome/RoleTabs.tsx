"use client";

import { useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";
import RoleArt from "./RoleArt";

/** Who it is for: three roles as outlined chips, and for each a short list beside a small drawn picture of what that person sees (see RoleArt). No photographs of people: the product is drawn, and no
 * one shown could be mistaken for a customer. */
const ROLES = [
  { id: "official", tone: "blue" },
  { id: "reviewer", tone: "green" },
  { id: "applicant", tone: "stone" },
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
            className="rt__tab" onClick={() => setAt(i)} onKeyDown={(e) => key(e, i)}>{k(`welcome.people.${r.id}.tab`)}</button>
        ))}
      </div>
      <div className="rt__panel" role="tabpanel" id="rt-panel" tabIndex={0} aria-labelledby={`rt-tab-${at}`} data-tone={role.tone}>
        <div className="rt__text" key={role.id}>
          <h3 className="wl-h3 rt__head">{k(`welcome.people.${role.id}.head`)}</h3>
          <ul className="wl-ticks">{[1, 2, 3].map((n) => <li key={n}>{k(`welcome.people.${role.id}.${n}`)}</li>)}</ul>
        </div>
        <div className="rt__art" key={`art-${role.id}`}><RoleArt role={role.id} /></div>
      </div>
    </div>
  );
}
