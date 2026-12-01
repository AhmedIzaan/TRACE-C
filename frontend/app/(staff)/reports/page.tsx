"use client";

import { useState } from "react";
import { LoadError, PageHead, Segmented, TableSkeleton, Tag } from "@/components/ui";
import { api, STAFF_STATE, type ApplicationState } from "@/lib/api";
import { plural } from "@/lib/format";
import { useApi } from "@/lib/useApi";

/** Numbers for supervisors (T10.2, J5): the backlog, days per round, rounds per application, and what reviewers did with what the checks found. Counts only; nothing per person. */
export default function ReportsPage() {
  const [days, setDays] = useState("90");
  const data = useApi(`reports:${days}`, () => api.reportsSummary(Number(days)));
  const d = data.data;
  const n = (v: number | null | undefined, unit = "") => (v === null || v === undefined ? "–" : `${v}${unit}`);

  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="Reports" docTitle="Reports" sub="How review is going. Counts for the county as a whole; nothing is shown per person." />
      <div className="tools">
        <Segmented label="Period" value={days} onChange={setDays} options={[{ value: "30", label: "30 days" }, { value: "90", label: "90 days" }, { value: "365", label: "Year" }]} />
      </div>
      {data.error && !d && <LoadError what="the reports" message={data.error} onRetry={data.reload} />}
      {data.loading && !d && <TableSkeleton rows={6} cols={3} />}
      {d && (
        <>
          <div className="repsum">
          <section className="section" aria-labelledby="rp-backlog">
            <div className="section__head"><h2 id="rp-backlog" className="section__title">Backlog</h2><span className="section__aside">{plural(d.backlog.open_total, "open application")}</span></div>
            <ul className="applist">
              {Object.entries(d.backlog.by_state).map(([s, c]) => (
                <li key={s} className="applist__item applist__item--bar" style={{ "--share": c / Math.max(1, ...Object.values(d.backlog.by_state)) } as React.CSSProperties}><span className="applist__name">{STAFF_STATE[s as ApplicationState]}</span><i className="rbar" aria-hidden /><span className="mono">{c}</span></li>
              ))}
              <li className="applist__item"><span className="applist__name">Tasks waiting for a person</span><span className="mono">{d.backlog.tasks_waiting}{d.backlog.tasks_overdue > 0 && <> <Tag tone="red">{d.backlog.tasks_overdue} overdue</Tag></>}</span></li>
            </ul>
          </section>

          <section className="section" aria-labelledby="rp-rounds">
            <div className="section__head"><h2 id="rp-rounds" className="section__title">Days per round</h2><span className="section__aside">{plural(d.rounds.released, "round")} sent in this period</span></div>
            <ul className="applist">
              <li className="applist__item"><span className="applist__name">From acceptance into review to the round sent: average</span><span className="mono">{n(d.rounds.average_days, " days")}</span></li>
              <li className="applist__item"><span className="applist__name">Median</span><span className="mono">{n(d.rounds.median_days, " days")}</span></li>
              <li className="applist__item"><span className="applist__name">From submission to the decision at intake: average ({d.rounds.submission_to_intake_decision_days.count})</span><span className="mono">{n(d.rounds.submission_to_intake_decision_days.average, " days")}</span></li>
            </ul>
          </section>

          <section className="section" aria-labelledby="rp-apps">
            <div className="section__head"><h2 id="rp-apps" className="section__title">Rounds per application</h2><span className="section__aside">{plural(d.rounds_per_application.approved, "approved application")}</span></div>
            <ul className="applist">
              {Object.entries(d.rounds_per_application.distribution).map(([k, c]) => (
                <li key={k} className="applist__item applist__item--bar" style={{ "--share": c / Math.max(1, ...Object.values(d.rounds_per_application.distribution)) } as React.CSSProperties}><span className="applist__name">{k === "1" ? "One round" : k === "2" ? "Two rounds" : "Three or more"}</span><i className="rbar" aria-hidden /><span className="mono">{c}</span></li>
              ))}
              <li className="applist__item"><span className="applist__name">Average</span><span className="mono">{n(d.rounds_per_application.average_rounds)}</span></li>
            </ul>
          </section>

          </div>

          <section className="section" aria-labelledby="rp-find">
            <div className="section__head"><h2 id="rp-find" className="section__title">What reviewers did with the findings</h2><span className="section__aside">{plural(d.findings.decided, "decision")} · {d.findings.dismissed} dismissed</span></div>
            {Object.keys(d.findings.by_agent).length === 0 ? <p className="helper">No findings were decided in this period.</p> : (
              <div className="tablewrap"><table className="dt">
                <thead><tr><th>Check</th><th className="shrink num">Confirmed</th><th className="shrink num">Edited</th><th className="shrink num">Dismissed</th><th className="shrink num">Dismissed share</th></tr></thead>
                <tbody>
                  {Object.entries(d.findings.by_agent).map(([agent, v]) => (
                    <tr key={agent}><td>{d.findings.agent_labels?.[agent] ?? agent.replace(/_/g, " ")}</td><td className="num">{v.confirmed}</td><td className="num">{v.edited}</td><td className="num">{v.dismissed}</td><td className="num">{v.dismissed_share === null ? "–" : `${Math.round(v.dismissed_share * 100)}%`}</td></tr>
                  ))}
                </tbody>
              </table></div>
            )}
            <p className="helper" style={{ marginTop: 8 }}>A high dismissed share means the check raises alarms people do not agree with.</p>
          </section>

          <section className="section" aria-labelledby="rp-export">
            <div className="section__head"><h2 id="rp-export" className="section__title">Your data</h2><span className="section__aside">The county&apos;s own records, as spreadsheets.</span></div>
            <ul className="applist">
              {(["applications", "comments", "timings"] as const).map((k) => (
                <li key={k} className="applist__item">
                  <div className="applist__text"><span className="applist__name">{k === "applications" ? "Applications" : k === "comments" ? "Comments and notes" : "Timings"}</span>
                    <span className="applist__meta">{k === "applications" ? "One row per application: state, dates, rounds, approval." : k === "comments" ? "Every comment and internal note, with answers." : "Every state change, submission, release and approval."}</span></div>
                  <a className="btn btn--tertiary btn--sm" href={api.exportCsvUrl(k)} download>Download CSV</a>
                </li>
              ))}
            </ul>
            <p className="helper" style={{ marginTop: 8 }}>A whole application, with its files, is a ZIP: open the application, Files and processing.</p>
          </section>
        </>
      )}
    </div>
  );
}
