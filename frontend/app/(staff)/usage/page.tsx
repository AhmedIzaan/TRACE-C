"use client";

import { useState } from "react";
import { LoadError, PageHead, Restricted, Segmented, TableSkeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { plural } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const num = (n: number) => n.toLocaleString();

/** AI usage for the county (T10.1, G3): calls, tokens, how much the cache answered, what failed, by step and day. Money only when a price is configured. */
export default function UsagePage() {
  const [days, setDays] = useState("30");
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const may = !!access.data?.actions.includes("usage.read");
  const data = useApi(may ? `usage:${days}` : null, () => api.usage(Number(days)));
  const d = data.data;
  if (access.data && !may) return <Restricted title="AI usage" who="Only county admins see AI usage." county={access.data.county.name} />;
  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="AI usage" docTitle="AI usage" sub="How much the model was asked to read for this county. An answer from the cache costs nothing." />
      <div className="tools"><Segmented label="Period" value={days} onChange={setDays} options={[{ value: "7", label: "7 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }]} /></div>
      {data.error && !d && <LoadError what="the usage" message={data.error} onRetry={data.reload} />}
      {!d && !data.error && <TableSkeleton rows={5} cols={4} />}
      {d && (
        <>
          <section className="section" aria-labelledby="us-budget">
            <div className="section__head"><h2 id="us-budget" className="section__title">Budget for {d.budget.month}</h2></div>
            {d.budget.limit === 0 && !d.budget.day_limit ? <p className="helper">No limit is set for this county.</p> : d.budget.limit === 0 ? <p className="helper">{num(d.budget.day_used)} of {num(d.budget.day_limit)} model calls used today.</p> : (
              <>
                <div className="meter" role="img" aria-label={`${d.budget.used} of ${d.budget.limit} model calls used`}><div className="meter__bar" style={{ width: `${Math.min(100, Math.round((d.budget.share ?? 0) * 100))}%` }} data-state={d.budget.reached ? "over" : d.budget.warn ? "warn" : "ok"} /></div>
                <p className="helper" style={{ marginTop: 8 }}>
                  {num(d.budget.used)} of {num(d.budget.limit)} model calls used this month ({num(d.budget.remaining ?? 0)} left). {d.budget.reached ? "The limit is reached: steps that read pages with the model will not start. Ask us to raise it." : d.budget.warn ? "Most of the budget is used." : "Answers from the cache do not count."}
                  {d.budget.day_limit > 0 && <> Today: {num(d.budget.day_used)} of {num(d.budget.day_limit)}{d.budget.day_reached ? ". The day's limit is reached; the AI steps start again tomorrow." : "."}</>}
                </p>
              </>
            )}
          </section>
          <section className="section" aria-labelledby="us-total">
            <div className="section__head"><h2 id="us-total" className="section__title">Totals</h2><span className="section__aside">{plural(d.total.calls, "call")}</span></div>
            <ul className="applist">
              <li className="applist__item"><span className="applist__name">Sent to the model</span><span className="mono">{num(d.total.api_calls)}</span></li>
              <li className="applist__item"><span className="applist__name">Answered from the cache</span><span className="mono">{num(d.total.cache_hits)}{d.total.cache_share !== null ? ` (${Math.round(d.total.cache_share * 100)}%)` : ""}</span></li>
              <li className="applist__item"><span className="applist__name">Tokens in / out</span><span className="mono">{num(d.total.tokens_in)} / {num(d.total.tokens_out)}</span></li>
              <li className="applist__item"><span className="applist__name">Failed calls</span><span className="mono">{num(d.total.failed)}</span></li>
              <li className="applist__item"><span className="applist__name">Cost</span><span className="mono">{d.total.cost_usd === null ? "not priced" : `$${d.total.cost_usd.toFixed(2)}`}</span></li>
            </ul>
            {d.total.cost_usd === null && <p className="helper" style={{ marginTop: 8 }}>No price is set for every model used, so no money figure is shown rather than a guess (config/model_prices.yaml).</p>}
          </section>
          <section className="section" aria-labelledby="us-step">
            <div className="section__head"><h2 id="us-step" className="section__title">By step</h2></div>
            {d.by_step.length === 0 ? <p className="helper">No calls in this period.</p> : (
              <div className="tablewrap"><table className="dt"><thead><tr><th>Step</th><th className="shrink num">Calls</th><th className="shrink num">To the model</th><th className="shrink num">Tokens in</th><th className="shrink num">Tokens out</th></tr></thead>
                <tbody>{d.by_step.map((s) => <tr key={s.step}><td>{s.step}</td><td className="num">{num(s.calls)}</td><td className="num">{num(s.api_calls)}</td><td className="num">{num(s.tokens_in)}</td><td className="num">{num(s.tokens_out)}</td></tr>)}</tbody></table></div>
            )}
          </section>
          <section className="section" aria-labelledby="us-day">
            <div className="section__head"><h2 id="us-day" className="section__title">By day</h2></div>
            {d.by_day.length > 0 && (
              <div className="tablewrap"><table className="dt"><thead><tr><th>Day</th><th className="shrink num">Calls</th><th className="shrink num">To the model</th><th className="shrink num">Tokens in</th></tr></thead>
                <tbody>{[...d.by_day].reverse().map((r) => <tr key={r.day}><td>{r.day}</td><td className="num">{num(r.calls)}</td><td className="num">{num(r.api_calls)}</td><td className="num">{num(r.tokens_in)}</td></tr>)}</tbody></table></div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
