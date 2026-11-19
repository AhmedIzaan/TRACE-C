"use client";

import { Add, TrashCan, Upload } from "@carbon/icons-react";
import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Checkbox, Empty, LoadError, Notice, PageHead, TableSkeleton, Tabs, Tag } from "@/components/ui";
import {
  api, ApiError, type AdoptedCode, type ConfigProblem, type DueRound, type DueRounds, type NumberPreview, type SettingsContent, type SettingsMeta,
} from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

type Tab = "codes" | "numbering" | "due" | "branding" | "emails" | "data" | "history";
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));
const today = () => new Date().toISOString().slice(0, 10);

/** Drop what the person left empty (empty text, empty lists and objects) so the server sees only what was set. */
function clean<T>(value: T): T {
  if (Array.isArray(value)) return value.map(clean).filter((x) => !(x && typeof x === "object" && Object.keys(x).length === 0)) as T;
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) {
      const c = clean(v);
      const empty = c === "" || c == null || (Array.isArray(c) && c.length === 0) || (typeof c === "object" && !Array.isArray(c) && Object.keys(c as object).length === 0);
      if (!empty) out[k] = c;
    }
    return out as T;
  }
  return value;
}

/** WCAG contrast of white text on a colour (the same as the server's check). */
function contrastWithWhite(color: string) {
  const ch = (i: number) => { const v = parseInt(color.slice(i, i + 2), 16) / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 1.05 / (0.2126 * ch(1) + 0.7152 * ch(3) + 0.0722 * ch(5) + 0.05);
}

type EditorProps = {
  c: SettingsContent; set: (change: (draft: SettingsContent) => void) => void; meta: SettingsMeta; disabled: boolean; bad: (path: string) => boolean;
};

/** An input that shows a field as invalid when the server named its path. */
function Field({ label, helper, invalid, children, className }: { label: string; helper?: string; invalid?: boolean; children: React.ReactNode; className?: string }) {
  return (
    <label className={`field${invalid ? " field--invalid" : ""}${className ? ` ${className}` : ""}`}>
      <span className="field__label">{label}</span>
      {children}
      {helper && <span className="helper">{helper}</span>}
    </label>
  );
}

// ---------- Codes ----------

function CodesTab({ c, set, meta, disabled, bad }: EditorProps) {
  const rows = c.codes ?? [];
  const [date, setDate] = useState(today());
  const adopted = useApi(/^\d{4}-\d{2}-\d{2}$/.test(date) ? `settings/adopted/${date}` : null, () => api.adoptedOn(date));
  const editionsOf = (code: string) => meta.editions.find((e) => e.code === code)?.editions ?? [];
  const patch = (i: number, p: Partial<AdoptedCode>) => set((d) => { d.codes![i] = { ...d.codes![i], ...p }; });
  return (
    <>
      <p className="muted" style={{ maxWidth: 720 }}>
        The editions your county has adopted and when each took effect. An application gets the edition in force on the day it was created.
        End the old edition the day before the new one starts. Describe local amendments in a short sentence of your own and link to the full text.
      </p>
      <datalist id="code-families">{meta.editions.map((e) => <option key={e.code} value={e.code}>{e.label}</option>)}</datalist>
      {rows.length === 0 && <Empty title="No adopted codes yet">Add the first one below.</Empty>}
      {rows.map((r, i) => {
        const known = editionsOf(r.code).find((e) => e.edition === r.edition);
        return (
          <div className="rowcard" key={i}>
            <div className="cells">
              <Field label="Code" invalid={bad(`codes/${i}/code`)} className="field--narrow">
                <input className="input" list="code-families" value={r.code} disabled={disabled} placeholder="CBC" onChange={(e) => patch(i, { code: e.target.value.trim() })} />
              </Field>
              <Field label="Edition" invalid={bad(`codes/${i}/edition`)} className="field--narrow">
                <input className="input" list={`editions-${i}`} value={r.edition} disabled={disabled} placeholder="2022" onChange={(e) => patch(i, { edition: e.target.value.trim() })} />
                <datalist id={`editions-${i}`}>{editionsOf(r.code).map((e) => <option key={e.edition} value={e.edition} />)}</datalist>
              </Field>
              <Field label="Effective from" invalid={bad(`codes/${i}/effective_from`)}>
                <input className="input" type="date" value={r.effective_from} disabled={disabled} onChange={(e) => patch(i, { effective_from: e.target.value })} />
              </Field>
              <Field label="Until (included)" invalid={bad(`codes/${i}/effective_to`)} helper="Empty: still in force.">
                <input className="input" type="date" value={r.effective_to ?? ""} disabled={disabled} onChange={(e) => patch(i, { effective_to: e.target.value || null })} />
              </Field>
              <div style={{ alignSelf: "flex-start", paddingTop: 28 }}>
                {known && (known.seeded ? <Tag tone="green">In the code library</Tag> : <Tag tone="yellow" title="A known edition, but we hold no section entries for it yet">Not in library yet</Tag>)}
              </div>
              {!disabled && (
                <button type="button" className="btn btn--ghost btn--icon" aria-label={`Remove ${r.code || "this"} ${r.edition}`} onClick={() => set((d) => { d.codes!.splice(i, 1); })}><TrashCan size={16} aria-hidden /></button>
              )}
            </div>
            <div className="cells" style={{ marginTop: 16 }}>
              <Field label="Local amendments (a short note in your own words)" className="field--wide" invalid={bad(`codes/${i}/amendments_note`)}>
                <input className="input" value={r.amendments_note ?? ""} disabled={disabled} maxLength={600} onChange={(e) => patch(i, { amendments_note: e.target.value })} />
              </Field>
              <Field label="Link to the amendments" className="field--wide" invalid={bad(`codes/${i}/amendments_url`)}>
                <input className="input" type="url" value={r.amendments_url ?? ""} disabled={disabled} placeholder="https://" onChange={(e) => patch(i, { amendments_url: e.target.value || null })} />
              </Field>
            </div>
          </div>
        );
      })}
      {!disabled && (
        <button type="button" className="btn btn--tertiary" onClick={() => set((d) => { (d.codes ??= []).push({ code: "", edition: "", effective_from: "" }); })}>
          Add an adopted code <Add size={16} aria-hidden />
        </button>
      )}
      <section className="section">
        <div className="section__head"><h2 className="section__title">Which edition applies on a date</h2></div>
        <div className="tools">
          <Field label="Date (by the saved settings)"><input className="input" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
        </div>
        {adopted.data && adopted.data.codes.length === 0 && <p className="muted">No code was in force on {date}.</p>}
        {adopted.data && adopted.data.codes.length > 0 && (
          <div className="tablewrap">
            <table className="dt">
              <thead><tr><th>Code</th><th>Edition</th><th>In force</th><th>Amendments</th></tr></thead>
              <tbody>
                {adopted.data.codes.map((a) => (
                  <tr key={a.code}>
                    <td className="mono">{a.code}</td><td>{a.edition}</td>
                    <td>{a.effective_from}{a.effective_to ? ` to ${a.effective_to}` : " onward"}</td>
                    <td>{a.amendments_note || <span className="muted">None noted</span>}{a.amendments_url && <> <a href={a.amendments_url} target="_blank" rel="noreferrer">Text</a></>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

// ---------- Numbering ----------

function Preview({ type, format, prefix, fallback }: { type: string; format: string; prefix: string; fallback: string }) {
  const [state, setState] = useState<{ ok: true; value: NumberPreview } | { ok: false; message: string } | null>(null);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      api.numberPreview(type, format || fallback, prefix).then((value) => live && setState({ ok: true, value })).catch((e) => live && setState({ ok: false, message: (e as Error).message }));
    }, 250);
    return () => { live = false; clearTimeout(timer); };
  }, [type, format, prefix, fallback]);
  if (!state) return <span className="muted">…</span>;
  return state.ok ? <span className="preview-line" aria-live="polite">{state.value.number}</span> : <span style={{ color: "var(--red-ink)" }}>{state.message}</span>;
}

function NumberingTab({ c, set, meta, disabled, bad }: EditorProps) {
  const n = c.numbering ?? {};
  const keys = useMemo(() => [...new Set([...meta.permit_types.map((t) => t.key), ...Object.keys(n.types ?? {})])], [meta.permit_types, n.types]);
  const nameOf = (key: string) => meta.permit_types.find((t) => t.key === key)?.name ?? key;
  const [target, setTarget] = useState<"default" | string>("default");
  const insert = (token: string) => {
    if (disabled) return;
    set((d) => {
      d.numbering ??= {};
      if (target === "default") d.numbering.format = (d.numbering.format ?? "") + token;
      else { d.numbering.types ??= {}; d.numbering.types[target] = { ...d.numbering.types[target], format: (d.numbering.types[target]?.format ?? d.numbering.format ?? "") + token }; }
    });
  };
  const patchType = (key: string, p: { prefix?: string; format?: string }) => set((d) => { d.numbering ??= {}; d.numbering.types ??= {}; d.numbering.types[key] = { ...d.numbering.types[key], ...p }; });
  return (
    <>
      <p className="muted" style={{ maxWidth: 720 }}>
        How applications are numbered. <span className="mono">{"{type}"}</span> is the permit type&apos;s prefix, <span className="mono">{"{yyyy}"}</span> and <span className="mono">{"{yy}"}</span> the year,{" "}
        <span className="mono">{"{mm}"}</span> the month and <span className="mono">{"{seq:5}"}</span> a counter with 5 digits. The counter starts again from 1 whenever the rest of the number changes
        (a new year, when the format has a year). Numbers are never reused.
      </p>
      <div className="settings-grid">
        <Field label="Format for every permit type" invalid={bad("numbering/format")} helper={`Empty: ${meta.default_format}`} className="span-2">
          <input className="input mono" value={n.format ?? ""} disabled={disabled} placeholder={meta.default_format} onFocus={() => setTarget("default")}
            onChange={(e) => set((d) => { d.numbering ??= {}; d.numbering.format = e.target.value; })} />
        </Field>
      </div>
      {!disabled && (
        <div className="chips" aria-label="Insert a token">
          {meta.number_tokens.map((t) => <button type="button" key={t} className="chip" onClick={() => insert(t)}>{t}</button>)}
          <span className="helper" style={{ alignSelf: "center" }}>adds to {target === "default" ? "the format above" : `the format of ${nameOf(target)}`}</span>
        </div>
      )}
      <section className="section">
        <div className="section__head"><h2 className="section__title">By permit type</h2></div>
        {keys.length === 0 && <Empty title="No permit types yet">Create a permit type first; its prefix and numbering are set here.</Empty>}
        {keys.length > 0 && (
          <div className="tablewrap">
            <table className="dt">
              <thead><tr><th>Permit type</th><th>Prefix</th><th>Own format (optional)</th><th>Next number</th></tr></thead>
              <tbody>
                {keys.map((key) => {
                  const t = n.types?.[key] ?? {};
                  return (
                    <tr key={key}>
                      <td>{nameOf(key)}<div className="helper mono">{key}</div></td>
                      <td style={{ width: 120 }}>
                        <input className="input mono" aria-label={`Prefix for ${nameOf(key)}`} value={t.prefix ?? ""} disabled={disabled} placeholder="BLD" maxLength={12} aria-invalid={bad(`numbering/types/${key}/prefix`)}
                          onChange={(e) => patchType(key, { prefix: e.target.value.toUpperCase() })} />
                      </td>
                      <td>
                        <input className="input mono" aria-label={`Format for ${nameOf(key)}`} value={t.format ?? ""} disabled={disabled} placeholder={n.format || meta.default_format} aria-invalid={bad(`numbering/types/${key}/format`)}
                          onFocus={() => setTarget(key)} onChange={(e) => patchType(key, { format: e.target.value })} />
                      </td>
                      <td><Preview type={key} format={t.format || n.format || ""} prefix={t.prefix ?? ""} fallback={meta.default_format} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <p className="helper" style={{ marginTop: 8 }}>The preview shows the number the next application would get with the settings above, saved or not. It does not use up a number.</p>
      </section>
    </>
  );
}

// ---------- Due days ----------

function RoundEditor({ label, round, onChange, disabled, fallback }: { label: string; round?: DueRound; onChange: (r: DueRound | undefined) => void; disabled: boolean; fallback?: DueRound }) {
  return (
    <div className="cells">
      <Field label={label} className="field--narrow">
        <input className="input" type="number" min={1} max={365} value={round?.days ?? ""} disabled={disabled} placeholder={fallback ? String(fallback.days) : "days"}
          onChange={(e) => onChange(e.target.value === "" ? undefined : { days: Number(e.target.value), calendar: round?.calendar ?? fallback?.calendar ?? "business" })} />
      </Field>
      <Field label="Counted as" className="field--narrow">
        <select className="select" value={round?.calendar ?? ""} disabled={disabled || !round} onChange={(e) => onChange({ days: round!.days, calendar: e.target.value as DueRound["calendar"] })}>
          {!round && <option value="">{fallback ? (fallback.calendar === "business" ? "Business days" : "Calendar days") : "-"}</option>}
          <option value="business">Business days</option>
          <option value="calendar">Calendar days</option>
        </select>
      </Field>
    </div>
  );
}

function DueTab({ c, set, meta, disabled, bad }: EditorProps) {
  const due = c.due_days ?? {};
  const keys = [...new Set([...meta.permit_types.map((t) => t.key), ...Object.keys(due.types ?? {})])];
  const nameOf = (key: string) => meta.permit_types.find((t) => t.key === key)?.name ?? key;
  const setRounds = (key: string | null, which: keyof DueRounds, r: DueRound | undefined) => set((d) => {
    d.due_days ??= {};
    const target: DueRounds = key === null ? (d.due_days.default ??= {}) : ((d.due_days.types ??= {})[key] ??= {});
    if (r) target[which] = r; else delete target[which];
  });
  const holidays = due.holidays ?? [];
  return (
    <>
      <p className="muted" style={{ maxWidth: 720 }}>
        How long a review may take, per round. A business day is Monday to Friday except the holidays listed below; the day an application arrives is not counted.
        A permit type without its own numbers uses the county&apos;s.
      </p>
      <section className="section" style={{ marginTop: 24 }}>
        <div className="section__head"><h2 className="section__title">Every permit type</h2></div>
        <div className="cells">
          <RoundEditor label="First review (days)" round={due.default?.first_review} disabled={disabled} onChange={(r) => setRounds(null, "first_review", r)} />
          <RoundEditor label="Resubmittal (days)" round={due.default?.resubmittal} disabled={disabled} onChange={(r) => setRounds(null, "resubmittal", r)} />
        </div>
      </section>
      <section className="section">
        <div className="section__head"><h2 className="section__title">By permit type</h2></div>
        {keys.length === 0 && <p className="muted">No permit types yet.</p>}
        {keys.map((key) => (
          <div className="rowcard" key={key}>
            <strong>{nameOf(key)}</strong> <span className="helper mono">{key}</span>
            <div className="cells" style={{ marginTop: 8 }}>
              <RoundEditor label="First review (days)" round={due.types?.[key]?.first_review} fallback={due.default?.first_review} disabled={disabled} onChange={(r) => setRounds(key, "first_review", r)} />
              <RoundEditor label="Resubmittal (days)" round={due.types?.[key]?.resubmittal} fallback={due.default?.resubmittal} disabled={disabled} onChange={(r) => setRounds(key, "resubmittal", r)} />
            </div>
          </div>
        ))}
      </section>
      <section className="section">
        <div className="section__head"><h2 className="section__title">Holidays</h2></div>
        {holidays.length === 0 && <p className="muted">None listed: only weekends are skipped.</p>}
        {holidays.map((h, i) => (
          <div className="cells" key={i} style={{ marginBottom: 8 }}>
            <Field label="Date" invalid={bad(`due_days/holidays/${i}/date`)} className="field--narrow">
              <input className="input" type="date" value={h.date} disabled={disabled} onChange={(e) => set((d) => { d.due_days!.holidays![i].date = e.target.value; })} />
            </Field>
            <Field label="Name" className="field--wide">
              <input className="input" value={h.name ?? ""} disabled={disabled} maxLength={100} onChange={(e) => set((d) => { d.due_days!.holidays![i].name = e.target.value; })} />
            </Field>
            {!disabled && <button type="button" className="btn btn--ghost btn--icon" aria-label={`Remove holiday ${h.date}`} onClick={() => set((d) => { d.due_days!.holidays!.splice(i, 1); })}><TrashCan size={16} aria-hidden /></button>}
          </div>
        ))}
        {!disabled && (
          <button type="button" className="btn btn--tertiary" onClick={() => set((d) => { d.due_days ??= {}; (d.due_days.holidays ??= []).push({ date: "", name: "" }); })}>
            Add a holiday <Add size={16} aria-hidden />
          </button>
        )}
      </section>
    </>
  );
}

// ---------- Branding ----------

function BrandingTab({ c, set, meta, disabled, bad, dirty, onUploaded, onError }: EditorProps & { dirty: boolean; onUploaded: () => void; onError: (m: string) => void }) {
  const b = c.branding ?? {};
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const color = b.primary_color ?? "";
  const valid = /^#[0-9a-fA-F]{6}$/.test(color);
  const ratio = valid ? contrastWithWhite(color) : null;
  const patch = (p: Partial<NonNullable<SettingsContent["branding"]>>) => set((d) => { d.branding = { ...d.branding, ...p }; });
  async function upload(f: File | undefined) {
    if (!f) return;
    if (f.size > meta.logo.max_bytes) { onError(`The logo is over ${Math.round(meta.logo.max_bytes / 1000)} KB.`); return; }
    setBusy(true);
    try { await api.uploadLogo(f); onUploaded(); } catch (e) { onError((e as Error).message); }
    setBusy(false);
    if (file.current) file.current.value = "";
  }
  return (
    <>
      <div className="settings-grid">
        <Field label="Display name" helper="Shown in the top bar." invalid={bad("branding/display_name")} className="span-2">
          <input className="input" value={b.display_name ?? ""} disabled={disabled} maxLength={120} onChange={(e) => patch({ display_name: e.target.value })} />
        </Field>
        <div className="span-2">
          <div className="cells">
            <Field label="Primary colour" invalid={bad("branding/primary_color")} className="field--narrow">
              <input className="input mono" value={color} disabled={disabled} placeholder="#0f62fe" maxLength={7} onChange={(e) => patch({ primary_color: e.target.value.trim() })} />
            </Field>
            <input type="color" className="swatch" aria-label="Pick the colour" value={valid ? color : "#0f62fe"} disabled={disabled} onChange={(e) => patch({ primary_color: e.target.value })} />
            {ratio !== null && (ratio >= meta.min_contrast
              ? <Tag tone="green">White text on it: {ratio.toFixed(1)}:1, readable</Tag>
              : <Tag tone="red">White text on it: {ratio.toFixed(1)}:1, too low (needs {meta.min_contrast}:1). Choose a darker colour.</Tag>)}
            {color && !valid && <Tag tone="yellow">Six hex digits, like #0f62fe</Tag>}
          </div>
          <span className="helper">Used for the line under the top bar.</span>
        </div>
        <Field label="Contact email" invalid={bad("branding/contact_email")}>
          <input className="input" type="email" value={b.contact_email ?? ""} disabled={disabled} onChange={(e) => patch({ contact_email: e.target.value })} />
        </Field>
        <Field label="Contact phone" invalid={bad("branding/contact_phone")}>
          <input className="input" value={b.contact_phone ?? ""} disabled={disabled} onChange={(e) => patch({ contact_phone: e.target.value })} />
        </Field>
        <Field label="Address" invalid={bad("branding/address")} className="span-2">
          <textarea className="textarea" rows={2} value={b.address ?? ""} disabled={disabled} maxLength={300} onChange={(e) => patch({ address: e.target.value })} />
        </Field>
      </div>
      <section className="section">
        <div className="section__head"><h2 className="section__title">Logo</h2></div>
        <div className="cells" style={{ alignItems: "center" }}>
          <div className="logo-box">{b.logo ? <img src={api.logoUrl(b.logo.sha256)} alt={`Logo of ${b.display_name ?? "the county"}`} /> : <span className="helper">No logo</span>}</div>
          {!disabled && (
            <div style={{ display: "grid", gap: 8 }}>
              <input ref={file} type="file" accept="image/png,image/jpeg" hidden onChange={(e) => upload(e.target.files?.[0])} />
              <button type="button" className="btn btn--tertiary" disabled={busy || dirty} onClick={() => file.current?.click()}>{b.logo ? "Replace logo" : "Upload logo"} <Upload size={16} aria-hidden /></button>
              {b.logo && <button type="button" className="btn btn--ghost" onClick={() => set((d) => { delete d.branding!.logo; })}>Remove logo (then save)</button>}
              <span className="helper">PNG or JPEG, up to {Math.round(meta.logo.max_bytes / 1000)} KB.{dirty ? " Save your other changes first: an upload is saved as its own version." : " An upload is saved as its own version at once."}</span>
            </div>
          )}
        </div>
      </section>
      <section className="section">
        <div className="section__head"><h2 className="section__title">In the top bar</h2></div>
        <div className="brand-preview" style={{ boxShadow: valid ? `inset 0 -3px 0 ${color}` : undefined }}>
          {b.logo && <img className="county__logo" src={api.logoUrl(b.logo.sha256)} alt="" />}
          <span>{b.display_name || "Your county"}</span>
        </div>
      </section>
    </>
  );
}

// ---------- Emails ----------

const SAMPLE: Record<string, string> = { county: "Your County", inviter: "Alex Example", role: "reviewer", days: "7", name: "Pat Admin", grantee_name: "Sam Support", left: "3 hours" };
const fillSample = (text: string, allowed: string[]) => text.replace(/\{([a-z_]+)\}/g, (m, k: string) => (allowed.includes(k) && SAMPLE[k] ? SAMPLE[k] : m));

const STAFF_MAILS: [keyof NonNullable<SettingsContent["notifications"]>, string][] = [
  ["task_assigned", "A task is given to someone: they are emailed"],
  ["task_due_soon", "A task is due today or tomorrow: the person who has it is emailed, once"],
  ["task_overdue", "A task becomes overdue: the person who has it (or its queue) is emailed, once"],
  ["overdue_digest", "While any task is overdue: the county admins and review leads get one email a day listing them"],
];

function EmailsTab({ c, set, meta, disabled, bad }: EditorProps) {
  const patch = (name: string, p: { subject?: string; intro?: string }) => set((d) => { d.emails ??= {}; d.emails[name] = { ...d.emails[name], ...p }; });
  return (
    <>
      <h2 className="section__title">Staff emails</h2>
      <p className="muted" style={{ maxWidth: 720, margin: "8px 0 16px" }}>Which reminders your staff get. All are on unless you switch them off. A task that has no one assigned goes to its queue&apos;s members, or, when the queue is open to everyone, only to the leads.</p>
      <div className="checks" style={{ marginBottom: 32 }}>
        {STAFF_MAILS.map(([key, label]) => (
          <Checkbox key={key} label={label} checked={c.notifications?.[key] !== false} onChange={() => { if (!disabled) set((d) => { d.notifications = { ...d.notifications, [key]: d.notifications?.[key] === false }; }); }} />
        ))}
      </div>
      <h2 className="section__title">Wording of the emails</h2>
      <p className="muted" style={{ maxWidth: 720 }}>
        Reword the subject and add an introduction line to the emails sent in your county&apos;s name. Only the placeholders listed under a mail are filled in; the rest of the mail stays as it is.
        Leave a field empty to keep the standard wording.
      </p>
      {meta.email_templates.map((t) => {
        const o = c.emails?.[t.name] ?? {};
        return (
          <div className="rowcard" key={t.name}>
            <strong className="mono">{t.name}</strong>
            <div className="settings-grid" style={{ marginTop: 16 }}>
              <Field label="Subject" invalid={bad(`emails/${t.name}/subject`)} helper={`Standard: ${t.default_subject}`} className="span-2">
                <input className="input" value={o.subject ?? ""} disabled={disabled} maxLength={150} placeholder={t.default_subject} onChange={(e) => patch(t.name, { subject: e.target.value })} />
              </Field>
              <Field label="Introduction line (after the greeting)" invalid={bad(`emails/${t.name}/intro`)} className="span-2">
                <input className="input" value={o.intro ?? ""} disabled={disabled} maxLength={500} onChange={(e) => patch(t.name, { intro: e.target.value })} />
              </Field>
            </div>
            <div className="chips" aria-label="Placeholders you can use">
              {t.placeholders.map((p) => (
                <button type="button" key={p} className="chip" disabled={disabled} onClick={() => patch(t.name, { intro: `${o.intro ?? ""}{${p}}` })}>{`{${p}}`}</button>
              ))}
            </div>
            {(o.subject || o.intro) && (
              <div className="helper" style={{ marginTop: 12 }}>
                Example: {o.subject ? <strong>{fillSample(o.subject, t.placeholders)}</strong> : "standard subject"}{o.intro && <> · {fillSample(o.intro, t.placeholders)}</>}
              </div>
            )}
          </div>
        );
      })}
    </>
  );
}

// ---------- Data use (B6) ----------

/** The switch for reuse of the county's decisions to improve our checks. Off unless the county agreed in writing; says who and when; shows exactly what would be copied. */
function DataUseTab({ c, set, disabled, bad }: EditorProps) {
  const d = c.data_use ?? {};
  const preview = useApi("data-use/preview", api.dataUsePreview);
  const patch = (p: Partial<NonNullable<SettingsContent["data_use"]>>) => set((x) => { x.data_use = { ...x.data_use, ...p }; });
  return (
    <>
      <p className="muted" style={{ maxWidth: 720 }}>
        By default we do not use anything from your county to improve our checks. If your county agrees, in writing, staff decisions on findings (confirmed, edited, dismissed) can be copied into our
        test sets with the application&apos;s name, address, people, licence, record number, emails and phone numbers removed. Nothing is ever sent to an AI provider for training. You can switch this off at any
        time: nothing new is copied after that, and every change is kept in the history.
      </p>
      <p className="datause__status" role="status">
        <Tag tone={d.improve_checks ? "yellow" : "green"}>{d.improve_checks ? "Sharing is on" : "Sharing is off"}</Tag>
        <span>{d.improve_checks
          ? `Agreed${d.agreed_by ? ` by ${d.agreed_by}` : ""}${d.agreed_on ? ` on ${d.agreed_on}` : ""}. Switch it off here at any time.`
          : "Nothing from your county is copied. This is the default."}</span>
      </p>
      <div className="rowcard">
        <Checkbox label="Our county agrees that staff decisions, with identifying details removed, may be used to improve the checks"
          checked={d.improve_checks === true} onChange={() => { if (!disabled) patch({ improve_checks: d.improve_checks !== true }); }} />
        {d.improve_checks && (
          <div className="form-row" style={{ marginTop: 16 }}>
            <Field label="Who at the county agreed, in writing" invalid={bad("data_use/agreed_by")}>
              <input className="input" value={d.agreed_by ?? ""} disabled={disabled} maxLength={200} onChange={(e) => patch({ agreed_by: e.target.value })} />
            </Field>
            <Field label="Date of the written agreement" invalid={bad("data_use/agreed_on")} className="field--narrow">
              <input className="input" type="date" max={today()} value={d.agreed_on ?? ""} disabled={disabled} onChange={(e) => patch({ agreed_on: e.target.value })} />
            </Field>
          </div>
        )}
      </div>
      <h3 className="section__title" style={{ marginTop: 32 }}>What would be copied</h3>
      {preview.error && !preview.data && <LoadError what="the preview" message={preview.error} onRetry={preview.reload} />}
      {preview.data && (
        <>
          <p className="helper" style={{ margin: "8px 0 16px" }}>
            {preview.data.enabled ? "The switch is on (as last saved)." : "The switch is off (as last saved): nothing is copied."} Your staff have made {preview.data.decisions} decision{preview.data.decisions === 1 ? "" : "s"} so far
            {Object.keys(preview.data.by_decision).length > 0 && <> ({Object.entries(preview.data.by_decision).map(([k, n]) => `${n} ${k}`).join(", ")})</>}.
          </p>
          {preview.data.enabled && preview.data.examples.length === 0 && <p className="muted">No decisions yet.</p>}
          {preview.data.examples.map((e, i) => (
            <div className="rowcard" key={i}>
              <div><Tag tone={e.decision === "dismissed" ? "gray" : "green"}>{e.decision}</Tag> <span className="mono helper">{e.agent}{e.kind ? ` · ${e.kind}` : ""}</span></div>
              <p style={{ marginTop: 8 }}>{e.edited_sentence ?? e.sentence}</p>
              {e.reason && <p className="helper">Reason: {e.reason}</p>}
            </div>
          ))}
        </>
      )}
    </>
  );
}

// ---------- History ----------

const PART: Record<string, string> = { branding: "Branding", codes: "Adopted codes", numbering: "Numbering", due_days: "Due days", emails: "Emails", notifications: "Staff emails", data_use: "Data use" };

function History() {
  const list = useApi("settings/history", api.settingsHistory);
  if (list.error && !list.data) return <LoadError what="the history" message={list.error} onRetry={list.reload} />;
  if (!list.data) return <TableSkeleton rows={4} cols={4} />;
  if (list.data.length === 0) return <Empty title="Nothing saved yet">The first save of these settings starts the history.</Empty>;
  return (
    <div className="tablewrap">
      <table className="dt">
        <thead><tr><th>Version</th><th>When</th><th>Who</th><th>Changed</th></tr></thead>
        <tbody>
          {list.data.map((v) => (
            <tr key={v.number}>
              <td>{v.number}</td><td>{fmtDateTime(v.created_at)}</td>
              <td>{v.created_by ?? <span className="muted">Unknown</span>} {v.actor_kind === "platform" && <Tag tone="blue">Platform</Tag>}</td>
              <td>{v.changed.map((p) => PART[p] ?? p).join(", ") || <span className="muted">Nothing</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- the page ----------

function CountySettings() {
  const access = useApi("access", api.access);
  const actions = access.data?.actions ?? [];
  const read = actions.includes("settings.read");
  const manage = actions.includes("settings.manage");
  const state = useApi(read ? "settings" : null, api.settings);
  const [tab, setTab] = useState<Tab>("codes");
  const [content, setContent] = useState<SettingsContent | null>(null);
  const [dirty, setDirty] = useState(false);
  const [problems, setProblems] = useState<ConfigProblem[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const loaded = state.data;
  useEffect(() => {
    if (!loaded) return;
    setContent(clone(loaded.content));
    setDirty(false);
  }, [loaded]);

  const set = (change: (draft: SettingsContent) => void) => {
    setContent((prev) => { const next = clone(prev ?? {}); change(next); return next; });
    setDirty(true);
    setNotice("");
  };
  const bad = (path: string) => problems.some((p) => p.path === path);

  async function save() {
    if (!content || !loaded) return;
    setBusy(true);
    setError("");
    setProblems([]);
    setNotice("");
    try {
      const saved = await api.saveSettings(clean(content), loaded.version?.number ?? 0);
      invalidate("settings");
      invalidate("access");
      invalidate("data-use/preview");
      setNotice(`Saved as version ${saved.version?.number}.`);
    } catch (e) {
      setProblems((e as ApiError).errors ?? []);
      setError((e as Error).message);
    }
    setBusy(false);
  }

  if (access.data && !read) {
    return (
      <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
        <PageHead title="County settings" />
        <Notice tone="yellow" title="You cannot see the county settings.">Staff of {access.data.county.name} can read them; county admins change them.</Notice>
      </div>
    );
  }
  const meta = loaded?.meta;
  const warnings = loaded?.warnings ?? [];
  const props = content && meta ? { c: content, set, meta, disabled: !manage, bad } : null;

  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="County settings" docTitle="County settings"
        sub={access.data ? (
          <>
            {access.data.branding.display_name || access.data.county.name}
            {loaded?.version ? <> · version {loaded.version.number}, saved {fmtDateTime(loaded.version.created_at)}{loaded.version.created_by ? ` by ${loaded.version.created_by}` : ""}</> : " · nothing saved yet"}
            {dirty && <> · <Tag tone="yellow">Unsaved changes</Tag></>}
          </>
        ) : undefined}
        actions={manage && loaded ? (
          <>
            <button className="btn btn--ghost" disabled={busy || !dirty} onClick={() => { setContent(clone(loaded.content)); setDirty(false); setProblems([]); setError(""); }}>Discard changes</button>
            <button className="btn btn--primary" disabled={busy || !dirty} onClick={save}>Save as version {(loaded.version?.number ?? 0) + 1}</button>
          </>
        ) : undefined} />
      {notice && <Notice tone="green" title={notice} />}
      {error && (
        <Notice tone="red" title={error}>
          {problems.length > 0 && <ul className="problems">{problems.map((p, i) => <li key={i}><span className="mono">{p.path || "settings"}</span>: {p.message}</li>)}</ul>}
        </Notice>
      )}
      {!manage && access.data && <Notice tone="blue" title="Read only">Only county admins change the county settings.</Notice>}
      {warnings.length > 0 && !dirty && (
        <Notice tone="yellow" title={`${warnings.length} thing${warnings.length === 1 ? "" : "s"} to look at`}>
          <ul className="problems">{warnings.map((p, i) => <li key={i}><span className="mono">{p.path}</span>: {p.message}</li>)}</ul>
        </Notice>
      )}
      {state.error && !loaded && <LoadError what="the county settings" message={state.error} onRetry={state.reload} />}
      {(access.loading || state.loading) && !loaded && <TableSkeleton rows={4} cols={4} />}
      {props && (
        <>
          <Tabs<Tab> label="County settings" value={tab} onChange={setTab} options={[
            { value: "codes", label: `Codes (${content!.codes?.length ?? 0})` }, { value: "numbering", label: "Numbering" }, { value: "due", label: "Due days" },
            { value: "branding", label: "Branding" }, { value: "emails", label: "Emails" }, { value: "data", label: "Data use" }, { value: "history", label: "History" }]} />
          <div style={{ marginTop: 24 }}>
            {tab === "codes" && <CodesTab {...props} />}
            {tab === "numbering" && <NumberingTab {...props} />}
            {tab === "due" && <DueTab {...props} />}
            {tab === "branding" && (
              <BrandingTab {...props} dirty={dirty} onError={(m) => { setError(m); setProblems([]); }}
                onUploaded={() => { invalidate("settings"); invalidate("access"); setError(""); setNotice("Logo saved as a new version."); }} />
            )}
            {tab === "emails" && <EmailsTab {...props} />}
            {tab === "data" && <DataUseTab {...props} />}
            {tab === "history" && <History />}
          </div>
        </>
      )}
    </div>
  );
}

export default function CountySettingsPage() {
  return <Suspense fallback={<div className="page"><TableSkeleton rows={4} cols={4} /></div>}><CountySettings /></Suspense>;
}
