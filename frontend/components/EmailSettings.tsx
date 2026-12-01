"use client";

import { useRef, useState } from "react";
import type { SettingsContent, SettingsMeta } from "@/lib/api";

type Props = {
  c: SettingsContent; set: (change: (draft: SettingsContent) => void) => void; meta: SettingsMeta; disabled: boolean; bad: (path: string) => boolean;
};
type Switch = keyof NonNullable<SettingsContent["notifications"]>;
type Part = "subject" | "intro";

const GROUPS = ["To applicants", "To staff", "Access", "Other"] as const;
// What each mail is called here and when it goes out (the platform's own names stay out of sight).
const ABOUT: Record<string, { group: (typeof GROUPS)[number]; name: string; when: string; toggle?: Switch }> = {
  application_submitted: { group: "To applicants", name: "Application received", when: "Sent to the applicant when they submit." },
  application_returned: { group: "To applicants", name: "Returned at intake", when: "Sent when intake returns an application. What your staff wrote is included below your introduction." },
  application_accepted: { group: "To applicants", name: "Accepted for review", when: "Sent when intake accepts an application." },
  application_corrections: { group: "To applicants", name: "Corrections requested", when: "Sent when a round of comments is released to the applicant." },
  application_approved: { group: "To applicants", name: "Approved", when: "Sent when an application is approved." },
  task_assigned: { group: "To staff", name: "Task assigned", when: "Sent to a person when a task is given to them.", toggle: "task_assigned" },
  task_due_soon: { group: "To staff", name: "Task due soon", when: "Sent once to the person who has a task due today or tomorrow.", toggle: "task_due_soon" },
  task_overdue: { group: "To staff", name: "Task overdue", when: "Sent once, to the person who has the task or to its queue, when it becomes overdue.", toggle: "task_overdue" },
  overdue_digest: { group: "To staff", name: "Daily overdue list", when: "One email a day to county admins and review leads while any task is overdue. Its wording is fixed.", toggle: "overdue_digest" },
  invite: { group: "Access", name: "Staff invitation", when: "Sent to someone invited to join the county's staff." },
  grant_created: { group: "Access", name: "Support access given", when: "Sent to every county admin when platform support is given access." },
  grant_expiring: { group: "Access", name: "Support access ending", when: "Sent to every county admin shortly before support access ends." },
};
const SAMPLE: Record<string, string> = {
  county: "Your County", inviter: "Alex Example", role: "reviewer", days: "7", name: "Pat Example", grantee_name: "Sam Support", left: "3 hours",
  record_number: "BLD-2026-00001", permit_type: "House", title: "Structural review", due: "Dec 4",
};

/** County settings, Emails: every email in a list, one editor beside it, and what the wording will look like. */
export default function EmailSettings({ c, set, meta, disabled, bad }: Props) {
  const templates = new Map(meta.email_templates.map((t) => [t.name, t]));
  const ids = [...new Set([...Object.keys(ABOUT).filter((id) => templates.has(id) || ABOUT[id].toggle), ...templates.keys()])];
  const about = (id: string) => ABOUT[id] ?? { group: "Other" as const, name: id.replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase()), when: "" };
  const [chosen, setChosen] = useState(ids[0]);
  const last = useRef<Part>("intro");
  const mail = about(chosen);
  const template = templates.get(chosen);
  const own = c.emails?.[chosen] ?? {};
  const on = !mail.toggle || c.notifications?.[mail.toggle] !== false;
  const patch = (p: Partial<Record<Part, string>>) => set((d) => { d.emails ??= {}; d.emails[chosen] = { ...d.emails[chosen], ...p }; });
  const county = c.branding?.display_name || SAMPLE.county;
  const fill = (text: string) => text.replace(/\{([a-z_]+)\}/g, (m, k: string) => (!template?.placeholders.includes(k) ? m : k === "county" ? county : SAMPLE[k] ?? m));
  const mark = (id: string) => {
    if (bad(`emails/${id}/subject`) || bad(`emails/${id}/intro`)) return <span className="mails__mark mails__mark--bad">Check</span>;
    const t = about(id).toggle;
    if (t && c.notifications?.[t] === false) return <span className="mails__mark">Off</span>;
    return c.emails?.[id]?.subject || c.emails?.[id]?.intro ? <span className="mails__mark">Reworded</span> : null;
  };
  const grouped = GROUPS.map((g) => ({ g, rows: ids.filter((id) => about(id).group === g) })).filter((x) => x.rows.length > 0);

  return (
    <div className="mails">
      <nav className="mails__list" aria-label="Emails">
        {grouped.map(({ g, rows }) => (
          <div key={g} className="mails__group">
            <h2 className="mails__heading">{g}</h2>
            <ul>
              {rows.map((id) => (
                <li key={id}><button type="button" className="mails__item" aria-current={id === chosen ? "true" : undefined} onClick={() => setChosen(id)}><span>{about(id).name}</span>{mark(id)}</button></li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <label className="field mails__pick">
        <span className="field__label">Email</span>
        <select className="select" value={chosen} onChange={(e) => setChosen(e.target.value)}>
          {grouped.map(({ g, rows }) => <optgroup key={g} label={g}>{rows.map((id) => <option key={id} value={id}>{about(id).name}</option>)}</optgroup>)}
        </select>
      </label>

      <section className="mails__edit" aria-labelledby="mail-name">
        <header className="mails__head">
          <h2 id="mail-name" className="mails__name">{mail.name}</h2>
          {mail.when && <p className="mails__when">{mail.when}</p>}
        </header>
        {mail.toggle && (
          <button type="button" role="switch" aria-checked={on} className="switch" disabled={disabled}
            onClick={() => set((d) => { d.notifications = { ...d.notifications, [mail.toggle!]: !on }; })}>
            <span className="switch__track" aria-hidden><span className="switch__knob" /></span>
            <span>{on ? "This email is sent" : "This email is switched off"}</span>
          </button>
        )}
        {template && (
          <>
            <label className={`field${bad(`emails/${chosen}/subject`) ? " field--invalid" : ""}`}>
              <span className="field__label">Subject</span>
              <input className="input" value={own.subject ?? ""} disabled={disabled} maxLength={150} placeholder={template.default_subject}
                onFocus={() => { last.current = "subject"; }} onChange={(e) => patch({ subject: e.target.value })} />
              <span className="helper">Leave empty to keep the standard subject.</span>
            </label>
            <label className={`field${bad(`emails/${chosen}/intro`) ? " field--invalid" : ""}`}>
              <span className="field__label">Introduction line</span>
              <textarea className="textarea" rows={3} value={own.intro ?? ""} disabled={disabled} maxLength={500}
                onFocus={() => { last.current = "intro"; }} onChange={(e) => patch({ intro: e.target.value })} />
              <span className="helper">Added after the greeting. The rest of the email stays as it is.</span>
            </label>
            {!disabled && (
              <div className="mails__insert">
                <span className="helper" id="mail-insert">Insert into the field you were typing in</span>
                <div className="chips" role="group" aria-labelledby="mail-insert">
                  {template.placeholders.map((p) => (
                    <button type="button" key={p} className="chip" onClick={() => patch({ [last.current]: `${own[last.current] ?? ""}{${p}}` })}>{p.replace(/_/g, " ")}</button>
                  ))}
                </div>
              </div>
            )}
            <figure className="mails__preview">
              <figcaption>Preview with example details</figcaption>
              <p className="mails__subject">{fill(own.subject || template.default_subject)}</p>
              <p>Hello,</p>
              {own.intro && <p>{fill(own.intro)}</p>}
              <p className="mails__rest">The standard text of this email follows.</p>
            </figure>
          </>
        )}
      </section>
    </div>
  );
}
