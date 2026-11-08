"use client";

import { ArrowRight, CheckmarkFilled, ErrorFilled, WarningAltFilled } from "@carbon/icons-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { Checkbox, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { Finding, FindingKind, KIND_LABEL } from "@/lib/findings";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

export default function FindingsPage() {
  const { id, project, findings, links, sheets, compare, steps, checked, toggleChecked } = useProjectData();
  const viewer = useViewer();
  const [kind, setKind] = useState<FindingKind | "all">("all");

  const ofKind = useMemo(() => findings.filter((f) => kind === "all" || f.kind === kind), [findings, kind]);
  const { mode, setMode, shown, counts } = useTriage(ofKind, (f) => f.id, () => true, checked);
  const kinds = (Object.keys(KIND_LABEL) as FindingKind[]).filter((k) => findings.some((f) => f.kind === k));

  const base = `/projects/${id}`;
  const loading = (links.loading && !links.data) || (sheets.loading && !sheets.data);
  const ran = steps.some((s) => s.status === "done");
  const total = findings.length;
  const doneAll = findings.filter((f) => checked.has(f.id)).length;
  const first = findings.find((f) => !checked.has(f.id));

  usePublishQueue(shown.map((f) => ({ id: f.id, pageId: f.pageId, focus: f.focus, exact: true })));
  const open = (f: Finding) => viewer.open(f.pageId, { focus: f.focus });

  const exportChecked = () => downloadCsv("checked-findings.csv", [
    ["Source", "Status", "Finding", "Where"],
    ...findings.filter((f) => checked.has(f.id)).map((f) => [KIND_LABEL[f.kind], f.status, f.sentence, f.where]),
  ]);

  return (
    <div className="page">
      <PageHead title="Findings" docTitle={project.data?.name ? `${project.data.name} findings` : "Findings"}
        sub={project.data ? `${project.data.name}. Everything the system could not confirm, from the drawings, the reports and the seals. Open one to see it boxed on the sheet.` : undefined} />

      {loading && <TableSkeleton rows={8} cols={4} />}
      {links.error && !links.data && <LoadError what="findings" message={links.error} onRetry={links.reload} />}

      {!loading && !ran && (
        <Empty title="Nothing has been extracted yet"
          action={<Link className="btn btn--primary" href={`${base}/setup`}>Upload files and run extraction <ArrowRight size={16} aria-hidden /></Link>}>
          Findings appear here once the sheets and reports have been read.
        </Empty>
      )}

      {!loading && ran && (
        <>
          {compare.error && !compare.data && (
            <p className="helper" style={{ marginBottom: 16 }}>Drawing and report comparisons are not available from this backend, so they are not listed.</p>
          )}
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
                <select className="select" style={{ width: 220 }} aria-label="Source" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
                  <option value="all">All sources</option>
                  {kinds.map((k) => <option key={k} value={k}>{KIND_LABEL[k]} ({findings.filter((f) => f.kind === k).length})</option>)}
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
                        const Icon = f.tone === "red" ? ErrorFilled : WarningAltFilled;
                        return (
                          <tr key={f.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                            aria-current={viewer.focus && viewer.focus === f.focus && viewer.pageId === f.pageId ? "true" : undefined}
                            onClick={() => open(f)}>
                            <td className="shrink keep"><Checkbox hideLabel label={`Mark finding on ${f.where} as checked`} checked={done} onChange={() => toggleChecked(f.id)} /></td>
                            <td className="keep"><Tag tone={f.tone === "red" ? "red" : "yellow"} icon={Icon}>{f.status}</Tag></td>
                            <td>
                              <div className="finding">{f.sentence}</div>
                              {f.sub && <div className="helper">{f.sub}</div>}
                              {f.also.length > 0 && (
                                <div className="rowflags" style={{ marginTop: 4 }}>
                                  {f.also.map((a) => (
                                    <button key={a.label} className="btn btn--ghost btn--sm" onClick={(e) => { e.stopPropagation(); viewer.open(a.pageId, { focus: a.focus }); }}>{a.label}</button>
                                  ))}
                                </div>
                              )}
                            </td>
                            <td className="shrink hide-narrow"><Mono>{f.where}</Mono></td>
                            <td className="shrink hide-narrow muted">{KIND_LABEL[f.kind]}</td>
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
