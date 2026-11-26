"use client";

import { ArrowRight } from "@carbon/icons-react";
import { useRef, useState } from "react";
import { t } from "@/lib/i18n";
import type { MessageKey } from "@/lib/messages/en";

/** The closing ask, kept to four short fields. It sends nothing itself: it opens the visitor's own email app with a message to the pilot address, ready to send, and says so first.
 * Three fields are required; the role is optional. */
const ROLES = ["official", "reviewer", "tech", "other"] as const;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function PilotForm({ address }: { address: string }) {
  const [v, setV] = useState({ name: "", email: "", county: "", role: "" });
  const [bad, setBad] = useState<{ name?: boolean; email?: boolean; county?: boolean }>({});
  const [sent, setSent] = useState(false);
  const refs = { name: useRef<HTMLInputElement>(null), email: useRef<HTMLInputElement>(null), county: useRef<HTMLInputElement>(null) };

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const next = { name: !v.name.trim(), email: !EMAIL.test(v.email.trim()), county: !v.county.trim() };
    setBad(next);
    const first = (["name", "email", "county"] as const).find((k) => next[k]);
    if (first) { refs[first].current?.focus(); return; }
    const role = v.role ? t(`welcome.pilot.role.${v.role}` as MessageKey) : "-";
    const vars = { name: v.name.trim(), email: v.email.trim(), county: v.county.trim(), role };
    window.location.href = `mailto:${address}?subject=${encodeURIComponent(t("welcome.pilot.mail.subject", vars))}&body=${encodeURIComponent(t("welcome.pilot.mail.body", vars))}`;
    setSent(true);
  }

  const field = (k: "name" | "email" | "county", type: string, auto: string) => (
    <div className="field">
      <label className="field__label" htmlFor={`pf-${k}`}>{t(`welcome.pilot.${k}` as MessageKey)}</label>
      <input id={`pf-${k}`} ref={refs[k]} className="input" type={type} autoComplete={auto} value={v[k]} aria-invalid={bad[k] || undefined} aria-describedby={bad[k] ? `pf-${k}-e` : undefined}
        onChange={(e) => { setV({ ...v, [k]: e.target.value }); if (bad[k]) setBad({ ...bad, [k]: false }); }} />
      {bad[k] && <p id={`pf-${k}-e`} className="pilot__error" role="alert">{t(`welcome.pilot.error.${k}` as MessageKey)}</p>}
    </div>
  );

  return (
    <form className="pilot__form" onSubmit={submit} noValidate>
      {field("name", "text", "name")}
      {field("email", "email", "email")}
      {field("county", "text", "organization")}
      <div className="field">
        <label className="field__label" htmlFor="pf-role">{t("welcome.pilot.role")}</label>
        <select id="pf-role" className="select" value={v.role} onChange={(e) => setV({ ...v, role: e.target.value })}>
          <option value="">{t("welcome.pilot.role.choose")}</option>
          {ROLES.map((r) => <option key={r} value={r}>{t(`welcome.pilot.role.${r}` as MessageKey)}</option>)}
        </select>
      </div>
      <button type="submit" className="btn btn--primary pilot__submit">{t("welcome.pilot.submit")} <ArrowRight size={16} aria-hidden /></button>
      <p className="pilot__write">{t("welcome.pilot.write", { address })}</p>
      {sent && <p className="pilot__sent" role="status">{t("welcome.pilot.sent", { address })}</p>}
    </form>
  );
}
