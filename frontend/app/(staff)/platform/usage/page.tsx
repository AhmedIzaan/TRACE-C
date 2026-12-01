"use client";

import { ArrowLeft } from "@/components/icons";
import Link from "next/link";
import { useState } from "react";
import Modal from "@/components/Modal";
import { LoadError, Notice, PageHead, Segmented, TableSkeleton, Tag } from "@/components/ui";
import { api, type PlatformUsage } from "@/lib/api";
import { invalidate, useApi } from "@/lib/useApi";

const num = (n: number) => n.toLocaleString();
const SOURCE = { platform: "set here", file: "file", default: "default" } as const;
type County = PlatformUsage["counties"][number];

/** Set one county's budget (G3): calls per month and per day. Empty month = the file's number again; 0 = no limit; empty day = no daily cap. */
function BudgetDialog({ county, onClose, onDone }: { county: County; onClose: () => void; onDone: (message: string) => void }) {
  const [month, setMonth] = useState(county.source === "platform" ? String(county.limit) : "");
  const [day, setDay] = useState(county.day_limit ? String(county.day_limit) : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const number = (s: string) => (s.trim() === "" ? null : Number(s));
  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.setCountyBudget(county.id!, number(month), number(day));
      onDone(`Budget of ${county.name} saved.`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title={`AI budget: ${county.name}`} onClose={onClose}
      footer={<><button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button><button type="submit" form="budget-form" className="btn btn--primary" disabled={busy}>Save</button></>}>
      <form id="budget-form" className="auth__form" onSubmit={save}>
        <p className="helper">Model calls sent to the provider; answers from the cache do not count. Right now the county has {num(county.limit)} a month ({SOURCE[county.source]}){county.day_limit ? ` and ${num(county.day_limit)} a day` : ""}. The county is emailed at 80% and when the budget is used up.</p>
        <label className="field">
          <span className="field__label">Calls per month</span>
          <input className="input" inputMode="numeric" pattern="[0-9]*" value={month} onChange={(e) => setMonth(e.target.value)} placeholder="Empty: the file's number" />
          <span className="helper">0 means no limit. Empty goes back to the file&apos;s number.</span>
        </label>
        <label className="field">
          <span className="field__label">Calls per day (optional)</span>
          <input className="input" inputMode="numeric" pattern="[0-9]*" value={day} onChange={(e) => setDay(e.target.value)} />
          <span className="helper">Holds the AI steps for the rest of the day, so a loop cannot use the month in an hour. Empty or 0: no daily cap.</span>
        </label>
        {error && <Notice tone="red" title="Not saved">{error}</Notice>}
      </form>
    </Modal>
  );
}

/** AI usage of every county for the platform root (T10.1): model calls, cache answers, failures, tokens, and this month against each county's budget (G3). Counts only. */
export default function PlatformUsage() {
  const [days, setDays] = useState("30");
  const data = useApi(`platform-usage:${days}`, () => api.platformUsage(Number(days)));
  const d = data.data;
  const [editing, setEditing] = useState<County | null>(null);
  const [notice, setNotice] = useState("");
  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="AI usage, all counties" docTitle="AI usage, all counties" sub="Model calls sent to the provider, answers from the cache, and each county's budget for this month. Counts only."
        actions={<Link href="/platform" className="btn btn--ghost"><ArrowLeft size={16} aria-hidden /> Counties</Link>} />
      <div className="tools"><Segmented label="Period" value={days} onChange={setDays} options={[{ value: "7", label: "7 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }]} /></div>
      {notice && <Notice tone="green" title={notice} />}
      {data.error && !d && <LoadError what="the usage" message={data.error} onRetry={data.reload} />}
      {data.loading && !d && <TableSkeleton rows={5} cols={5} />}
      {d && (
        <>
          <section className="section" aria-labelledby="pu-counties">
            <div className="section__head"><h2 id="pu-counties" className="section__title">By county</h2><span className="section__aside">{num(d.total.api_calls)} calls sent · {num(d.total.cache_hits)} from the cache · {num(d.total.failed)} failed</span></div>
            {d.counties.length === 0 ? <p className="helper">No calls in this period.</p> : (
              <div className="tablewrap" tabIndex={0} role="region" aria-label="AI use by county, table"><table className="dt"><thead><tr><th>County</th><th className="shrink num">Sent</th><th className="shrink num">Cache</th><th className="shrink num">Failed</th><th className="shrink num">Tokens in</th><th className="shrink num">Tokens out</th><th>Budget {d.month}</th><th className="shrink"><span className="sr-only">Change</span></th></tr></thead>
                <tbody>{d.counties.map((c) => (
                  <tr key={c.slug}>
                    <td>{c.name} <span className="mono helper">{c.slug}</span></td>
                    <td className="num">{num(c.api_calls)}</td><td className="num">{num(c.cache_hits)}</td><td className="num">{num(c.failed)}</td>
                    <td className="num">{num(c.tokens_in)}</td><td className="num">{num(c.tokens_out)}</td>
                    <td>{c.limit === 0 ? <span className="muted">No limit</span> : <>{num(c.month_calls)} of {num(c.limit)} {c.reached ? <Tag tone="red">Reached</Tag> : (c.share ?? 0) >= 0.8 ? <Tag tone="yellow">Most used</Tag> : null}{c.day_limit ? <span className="helper"> · {num(c.day_limit)} a day</span> : null} <span className="helper">({SOURCE[c.source]})</span></>}</td>
                    <td>{c.id && <button type="button" className="btn btn--tertiary btn--sm" onClick={() => { setNotice(""); setEditing(c); }}>Change<span className="sr-only"> budget of {c.name}</span></button>}</td>
                  </tr>))}</tbody></table></div>
            )}
          </section>
          <section className="section" aria-labelledby="pu-step">
            <div className="section__head"><h2 id="pu-step" className="section__title">By step, all counties</h2></div>
            {d.by_step.length > 0 && (
              <div className="tablewrap" tabIndex={0} role="region" aria-label="AI use by step, table"><table className="dt"><thead><tr><th>Step</th><th className="shrink num">Sent</th><th className="shrink num">Cache</th><th className="shrink num">Failed</th><th className="shrink num">Tokens in</th></tr></thead>
                <tbody>{d.by_step.map((s) => <tr key={s.step}><td>{s.step}</td><td className="num">{num(s.api_calls)}</td><td className="num">{num(s.cache_hits)}</td><td className="num">{num(s.failed)}</td><td className="num">{num(s.tokens_in)}</td></tr>)}</tbody></table></div>
            )}
          </section>
          <section className="section" aria-labelledby="pu-day">
            <div className="section__head"><h2 id="pu-day" className="section__title">By day, all counties</h2></div>
            {d.by_day.length > 0 && (
              <div className="tablewrap" tabIndex={0} role="region" aria-label="AI use by day, table"><table className="dt"><thead><tr><th>Day</th><th className="shrink num">Sent</th><th className="shrink num">Cache</th><th className="shrink num">Failed</th><th className="shrink num">Tokens in</th></tr></thead>
                <tbody>{[...d.by_day].reverse().map((r) => <tr key={r.day}><td>{r.day}</td><td className="num">{num(r.api_calls)}</td><td className="num">{num(r.cache_hits)}</td><td className="num">{num(r.failed)}</td><td className="num">{num(r.tokens_in)}</td></tr>)}</tbody></table></div>
            )}
          </section>
        </>
      )}
      {editing && <BudgetDialog county={editing} onClose={() => setEditing(null)} onDone={(m) => { setEditing(null); setNotice(m); invalidate(`platform-usage:${days}`); data.reload(); }} />}
    </div>
  );
}
