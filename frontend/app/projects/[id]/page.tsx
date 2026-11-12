"use client";

import { ArrowRight, CheckmarkFilled, ErrorFilled, InformationFilled, WarningAltFilled } from "@carbon/icons-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Checkbox, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { agentLabel, Finding } from "@/lib/findings";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

export default function FindingsPage() {
  const { id, project, findings, findingsApi, steps, checked, toggleChecked } = useProjectData();
  const viewer = useViewer();
  const [agent, setAgent] = useState<string>("all");

  const ofKind = useMemo(() => findings.filter((f) => agent === "all" || f.agent === agent), [findings, agent]);
  const { mode, setMode, shown, counts } = useTriage(ofKind, (f) => f.id, () => true, checked);
  const agents = [...new Set(findings.map((f) => f.agent))];

  const base = `/projects/${id}`;
  const loading = findingsApi.loading && !findingsApi.data;
  const ran = steps.some((s) => s.status === "done");
  const total = findings.length;
  const doneAll = findings.filter((f) => checked.has(f.id)).length;
  const first = findings.find((f) => !checked.has(f.id) && f.pageId);

  usePublishQueue(shown.flatMap((f) => (f.pageId ? [{ id: f.id, pageId: f.pageId, focus: f.focus, exact: true }] : [])));
  const open = (f: Finding) => { if (f.pageId) viewer.open(f.pageId, { focus: f.focus }); };

  const exportChecked = () => downloadCsv("checked-findings.csv", [
    ["Source", "Status", "Finding", "Where"],
    ...findings.filter((f) => checked.has(f.id)).map((f) => [agentLabel(f.agent), f.status, f.sentence, f.where]),
  ]);

  return (
    <div className="page">
      <PageHead title="Findings" docTitle={project.data?.name ? `${project.data.name} findings` : "Findings"}
        sub={project.data ? `${project.data.name}. Everything the system could not confirm, from the drawings, the reports and the seals. Open one to see it boxed on the sheet.` : undefined} />

      {loading && <TableSkeleton rows={8} cols={4} />}
      {findingsApi.error && !findingsApi.data && <LoadError what="findings" message={findingsApi.error} onRetry={findingsApi.reload} />}

      {!loading && !ran && (
        <Empty title="Nothing has been extracted yet"
          action={<Link className="btn btn--primary" href={`${base}/setup`}>Upload files and run extraction <ArrowRight size={16} aria-hidden /></Link>}>
          Findings appear here once the sheets and reports have been read.
        </Empty>
      )}

      {!loading && ran && (
        <>
          {total > 0 && (
            <div className="startbar">
              <div className="startbar__text">
                <span><b>{total - doneAll}</b> of {total} left to check</span>
                <div className="progress" role="progressbar" aria-label="Review progress" aria-valuemin={0} aria-valuemax={total} aria-valuenow={doneAll}>
                  <i style={{ transform: `scaleX(${doneAll / total})` }} />
                </div>
              </div>
              {first && <button className="btn btn--primary" onClick={() => open(first)}>{doneAll ? "Continue reviewing" : "Start reviewing"} <ArrowRight size={16} aria-hidden /></button>}
            </div>
          )}

          {total === 0 ? (
            <Empty title="Nothing to check">The reports agree with the drawings, every reference lands, and no seal has expired.</Empty>
          ) : (
            <>
              <div className="tools">
                <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
                <select className="select" style={{ width: 220 }} aria-label="Source" value={agent} onChange={(e) => setAgent(e.target.value)}>
                  <option value="all">All sources</option>
                  {agents.map((a) => <option key={a} value={a}>{agentLabel(a)} ({findings.filter((f) => f.agent === a).length})</option>)}
                </select>
                <span className="count-line" aria-live="polite">{plural(shown.length, "finding")}</span>
              </div>
              <TickNote count={doneAll} onExport={exportChecked} />

              {shown.length === 0 ? (
                <Empty title={mode === "todo" ? "Every finding is checked" : "Nothing to show"}>
                  {mode === "todo" ? "Switch to Checked to review your ticks." : "Nothing matches this view."}
                </Empty>
              ) : (
                <div className="tablewrap" onKeyDown={rowKeys}>
                  <table className="dt">
                    <thead>
                      <tr>
                        <th className="shrink"><span className="sr-only">Checked</span></th>
                        <th className="shrink">Status</th>
                        <th>Finding</th>
                        <th className="shrink hide-narrow">Where</th>
                        <th className="shrink hide-narrow">Source</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((f, i) => {
                        const done = checked.has(f.id);
                        const Icon = f.tone === "red" ? ErrorFilled : f.tone === "yellow" ? WarningAltFilled : InformationFilled;
                        return (
                          <tr key={f.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                            aria-current={f.pageId && viewer.focus === f.focus && viewer.pageId === f.pageId ? "true" : undefined}
                            onClick={() => open(f)}>
                            <td className="shrink keep"><Checkbox hideLabel label={f.where ? `Mark finding on ${f.where} as checked` : "Mark finding as checked"} checked={done} onChange={() => toggleChecked(f.id)} /></td>
                            <td className="keep"><Tag tone={f.tone} icon={Icon}>{f.status}</Tag></td>
                            <td>
                              <div className="finding">{f.sentence}</div>
                              {f.sub && <div className="helper">{f.sub}</div>}
                              {f.also.length > 0 && (
                                <div className="rowflags" style={{ marginTop: 4 }}>
                                  {f.also.map((a, k) => (
                                    <button key={k} className="btn btn--ghost btn--sm" onClick={(e) => { e.stopPropagation(); viewer.open(a.pageId, { focus: a.focus }); }}>{a.label}</button>
                                  ))}
                                </div>
                              )}
                            </td>
                            <td className="shrink hide-narrow">{f.where && <Mono>{f.where}</Mono>}</td>
                            <td className="shrink hide-narrow muted">{agentLabel(f.agent)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
          {total > 0 && doneAll === total && (
            <p className="helper" style={{ marginTop: 16 }}><CheckmarkFilled size={16} aria-hidden style={{ verticalAlign: "-3px", fill: "var(--green)" }} /> Every finding is ticked.</p>
          )}
        </>
      )}
    </div>
  );
}
