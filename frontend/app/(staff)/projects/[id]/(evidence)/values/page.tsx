"use client";

import { CheckmarkFilled, WarningAltFilled } from "@/components/icons";
import { useMemo, useState } from "react";
import CorrectDialog from "@/components/CorrectDialog";
import { Checkbox, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { Fact } from "@/lib/api";
import { factNeedsCheck, useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { fmtMonth, plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { factProblem, factValue, GROUPS, SOURCE_LABEL, topicInfo } from "@/lib/topics";
import { useViewer } from "@/lib/viewer";

type From = "drawings" | "reports";

export default function ValuesPage() {
  const { id, facts, documents, sheetByPage, checked, toggleChecked, steps, refresh } = useProjectData();
  const [fixing, setFixing] = useState<Fact | null>(null);
  const viewer = useViewer();
  const [from, setFrom] = useState<From>("drawings");

  const docKind = useMemo(() => new Map((documents.data ?? []).map((d) => [d.id, d])), [documents.data]);
  const ofSource = useMemo(
    () => (facts.data ?? []).filter((f) => (docKind.get(f.document_id)?.kind === "drawing_set") === (from === "drawings")),
    [facts.data, docKind, from],
  );
  const { mode, setMode, shown, counts } = useTriage(ofSource, (f) => f.id, factNeedsCheck, checked);

  const grouped = useMemo(() => GROUPS.map((group) => ({
    group,
    rows: shown.filter((f) => topicInfo(f.topic).group === group)
      .sort((a, b) => topicInfo(a.topic).label.localeCompare(topicInfo(b.topic).label) || a.page - b.page),
  })).filter((g) => g.rows.length), [shown]);
  const ordered = grouped.flatMap((g) => g.rows);

  const focusOf = (f: Fact) => (f.box ? `fact:${f.id}` : null);
  usePublishQueue(ordered.map((f) => ({ id: f.id, pageId: f.page_id, focus: focusOf(f), exact: true })));

  const where = (f: Fact) => {
    const n = sheetByPage.get(f.page_id)?.number;
    return n ? `${n} · p. ${f.page}` : `p. ${f.page}`;
  };
  const label = (f: Fact) => {
    const d = docKind.get(f.document_id);
    return d?.date ? `${fmtMonth(d.date)} report` : d?.firm || f.file_name;
  };
  const exportChecked = () => downloadCsv("checked-design-values.csv", [
    ["Group", "Value for", "Value", "Applies to", "Where", "Quote"],
    ...ofSource.filter((f) => checked.has(f.id)).map((f) => [topicInfo(f.topic).group, topicInfo(f.topic).label, factValue(f), f.condition ?? "", where(f), f.quote]),
  ]);
  const ran = steps.some((s) => s.status === "done");

  return (
    <div className="page">
      <PageHead title="Design values"
        sub="The soil, seismic, load, material and code values the drawings (or a report) state. Open a row to see the printed text boxed on its page." />

      {facts.loading && !facts.data && <TableSkeleton rows={8} cols={5} />}
      {facts.error && !facts.data && <LoadError what="design values" message={facts.error} onRetry={facts.reload} />}
      {facts.data && !facts.data.length && (
        <Empty title="No design values were read">{ran ? "The facts step has not found any, or has not been run for this application." : "The files have not been processed yet."}</Empty>
      )}

      {facts.data && facts.data.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Read from" value={from} onChange={setFrom} options={[{ value: "drawings", label: "Drawings" }, { value: "reports", label: "Reports" }]} />
            <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
            <span className="count-line" aria-live="polite">{plural(ordered.length, "value")}</span>
          </div>
          <TickNote count={counts.done} onExport={exportChecked} />

          {ordered.length === 0 ? (
            <Empty scene={mode === "todo" ? "done" : "search"} title={mode === "todo" ? "Every value is confirmed" : "Nothing to show"}>
              {mode === "todo" ? "Switch to All to see the values." : `No ${from === "drawings" ? "drawing" : "report"} values in this view.`}
            </Empty>
          ) : grouped.map(({ group, rows }) => (
            <section key={group} className="section" style={{ marginTop: 32 }}>
              <div className="section__head"><h2 className="section__title">{group}</h2><span className="helper">{rows.length}</span></div>
              <div className="tablewrap" onKeyDown={rowKeys}>
                <table className="dt">
                  <thead>
                    <tr>
                      <th className="shrink"><span className="sr-only">Checked</span></th>
                      <th>Value for</th>
                      <th className="shrink">Value</th>
                      <th>Printed as</th>
                      <th className="shrink hide-narrow">Where</th>
                      <th className="shrink">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((f, i) => {
                      const done = checked.has(f.id);
                      const problem = factProblem(f);
                      return (
                        <tr key={f.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                          aria-current={viewer.focus === `fact:${f.id}` ? "true" : undefined}
                          onClick={() => viewer.open(f.page_id, { focus: focusOf(f) })}>
                          <td className="shrink keep">
                            {problem ? <Checkbox hideLabel label={`Mark ${topicInfo(f.topic).label} as checked`} checked={done} onChange={() => toggleChecked(f.id)} /> : <span />}
                          </td>
                          <td>
                            {topicInfo(f.topic).label}
                            {f.condition && <div className="helper clip" title={f.condition}>{f.condition}</div>}
                            {from === "reports" && <div className="helper">{label(f)}</div>}
                          </td>
                          <td className="shrink"><Mono>{factValue(f)}</Mono>{f.corrected && Object.keys(f.corrected).length > 0 && <div><Tag tone="blue" title="A reviewer corrected the reading">Corrected</Tag></div>}
                            <div><button className="link-btn rowfix" onClick={(e) => { e.stopPropagation(); setFixing(f); }}>Correct</button></div></td>
                          <td><div className="quote clip" title={f.quote}>{f.quote.replace(/\s+/g, " ")}</div><div className="helper">{SOURCE_LABEL[f.source]}</div></td>
                          <td className="shrink hide-narrow"><Mono>{where(f)}</Mono></td>
                          <td className="keep">
                            {problem
                              ? <Tag tone="yellow" icon={WarningAltFilled} title={problem}>Needs check</Tag>
                              : <Tag tone="green" icon={CheckmarkFilled}>Confirmed</Tag>}
                            {problem && <div className="helper" style={{ marginTop: 4, maxWidth: "28ch" }}>{problem}</div>}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          ))}
        </>
      )}
      {fixing && (
        <CorrectDialog projectId={id} target="facts" rowId={fixing.id} title={`Correct ${topicInfo(fixing.topic).label}`} onClose={() => setFixing(null)}
          fields={[{ field: "value_text", label: "Value as printed", value: fixing.value_text }, { field: "value_num", label: "Number", value: fixing.value_num === null ? "" : String(fixing.value_num), number: true },
                   { field: "unit", label: "Unit", value: fixing.unit ?? "" }]} inForce={fixing.corrected}
          onDone={() => { setFixing(null); refresh(); }} />
      )}
    </div>
  );
}
