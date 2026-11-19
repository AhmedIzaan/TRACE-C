"use client";

import { ChevronRight } from "@carbon/icons-react";
import { Fragment, useMemo, useState } from "react";
import { Checkbox, Empty, LoadError, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { CompareRow, Fact } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { fmtMonth, plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { COMPARE, factValue, factValueShort, SOURCE_LABEL, topicInfo } from "@/lib/topics";
import { useViewer } from "@/lib/viewer";

const values = (facts: Fact[]) => [...new Set(facts.map(factValue))].join(" or ");
const cell = (facts: Fact[]) => [...new Set(facts.map((f) => factValueShort(f)))].join(" or ");

export default function ComparePage() {
  const { compare, documents, sheetByPage, checked, toggleChecked, isCompareTodo } = useProjectData();
  const viewer = useViewer();
  const [openRow, setOpenRow] = useState<string | null>(null);

  const docs = useMemo(() => new Map((documents.data ?? []).map((d) => [d.id, d])), [documents.data]);
  // One column per dated report, oldest first, so the newest sits last.
  const reports = useMemo(() => {
    const seen = new Map<string, { id: string; date: string | null; name: string }>();
    for (const row of compare.data ?? []) for (const r of row.reports) {
      if (!seen.has(r.document)) {
        const d = docs.get(r.document);
        seen.set(r.document, { id: r.document, date: r.date, name: r.date ? fmtMonth(r.date) : d?.firm || d?.file_name || "Report" });
      }
    }
    return [...seen.values()].sort((a, b) => (a.date ?? "").localeCompare(b.date ?? ""));
  }, [compare.data, docs]);

  const { mode, setMode, shown, counts } = useTriage(compare.data, (r: CompareRow) => `cmp:${r.topic}`, (r) => isCompareTodo(r.topic), checked);
  const rows = useMemo(() => [...shown].sort((a, b) => COMPARE[a.status].rank - COMPARE[b.status].rank), [shown]);

  const focusOf = (f: Fact) => (f.box ? `fact:${f.id}` : null);
  usePublishQueue(rows.filter((r) => r.drawing[0]).map((r) => ({ id: `cmp:${r.topic}`, pageId: r.drawing[0].page_id, focus: focusOf(r.drawing[0]), exact: true })));

  const where = (f: Fact) => {
    const n = sheetByPage.get(f.page_id)?.number;
    return n ? `${n} · p. ${f.page}` : `p. ${f.page}`;
  };
  const exportChecked = () => downloadCsv("checked-comparisons.csv", [
    ["Value for", "Status", "Drawings", ...reports.map((r) => r.name)],
    ...(compare.data ?? []).filter((r) => checked.has(`cmp:${r.topic}`)).map((r) => [
      topicInfo(r.topic).label, COMPARE[r.status].label, values(r.drawing),
      ...reports.map((rep) => values(r.reports.find((x) => x.document === rep.id)?.facts ?? [])),
    ]),
  ]);

  const quote = (f: Fact) => (
    <figure className="quotebox" key={f.id}>
      <blockquote>{f.quote}</blockquote>
      <figcaption className="helper">{SOURCE_LABEL[f.source]}, {where(f)}</figcaption>
      <button className="btn btn--ghost btn--sm" onClick={() => viewer.open(f.page_id, { focus: focusOf(f) })}>Open on page</button>
    </figure>
  );

  return (
    <div className="page" style={{ maxWidth: 1400 }}>
      <PageHead title="Drawings vs reports"
        sub="Each design value the drawings state, next to what every geotechnical report says. Reports run oldest to newest, so a drawing that matches only an old column has not been updated." />

      {compare.loading && !compare.data && <TableSkeleton rows={8} cols={5} />}
      {compare.error && !compare.data && <LoadError what="the comparison" message={compare.error} onRetry={compare.reload} />}
      {compare.data && !compare.data.length && <Empty title="Nothing to compare">Needs design values from the drawings and at least one report.</Empty>}

      {compare.data && compare.data.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
            <span className="count-line" aria-live="polite">{plural(rows.length, "value")}</span>
          </div>
          <TickNote count={counts.done} onExport={exportChecked} />

          {rows.length === 0 ? (
            <Empty scene={mode === "todo" ? "done" : "search"} title={mode === "todo" ? "Nothing left to check" : "Nothing to show"}>
              {mode === "todo" ? "Switch to All to see every value." : "No values in this view."}
            </Empty>
          ) : (
            <div className="tablewrap" onKeyDown={rowKeys}>
              <table className="dt">
                <thead>
                  <tr>
                    <th className="shrink"><span className="sr-only">Checked</span></th>
                    <th>Value for</th>
                    <th>Drawings</th>
                    {reports.map((r) => <th key={r.id}>{r.name} report</th>)}
                    <th className="shrink">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => {
                    const meta = COMPARE[r.status];
                    const id = `cmp:${r.topic}`;
                    const done = checked.has(id);
                    const expanded = openRow === r.topic;
                    return (
                      <Fragment key={r.topic}>
                        <tr data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                          onClick={() => setOpenRow(expanded ? null : r.topic)}>
                          <td className="shrink keep"><Checkbox hideLabel label={`Mark ${topicInfo(r.topic).label} as checked`} checked={done} onChange={() => toggleChecked(id)} /></td>
                          <td className="keep"><span className="twist" data-open={expanded}><ChevronRight size={16} aria-hidden /></span> {topicInfo(r.topic).label}<span className="sr-only">{expanded ? ", details shown" : ", details hidden"}</span></td>
                          <td className="val" title={values(r.drawing)}>{r.drawing.length ? cell(r.drawing) : <span className="muted">Not stated</span>}</td>
                          {reports.map((rep) => {
                            const hit = r.reports.find((x) => x.document === rep.id);
                            return (
                              <td key={rep.id} className="val" data-same={hit ? hit.same : undefined} title={hit ? values(hit.facts) : undefined}>
                                {hit && hit.facts.length ? <>{cell(hit.facts)}{r.drawing.length > 0 && (hit.same ? <span className="sr-only"> (matches the drawings)</span> : <span className="sr-only"> (differs from the drawings)</span>)}</> : <span className="muted">–</span>}
                                {hit && hit.facts.length > 0 && r.drawing.length > 0 && <span className={`cmpmark cmpmark--${hit.same ? "same" : "diff"}`} aria-hidden>{hit.same ? " =" : " ≠"}</span>}
                              </td>
                            );
                          })}
                          <td className="keep"><Tag tone={meta.tone} icon={meta.icon}>{meta.label}</Tag></td>
                        </tr>
                        {expanded && (
                          <tr className="cmpdetail">
                            <td />
                            <td colSpan={reports.length + 3}>
                              <p className="helper" style={{ marginBottom: 12 }}>{meta.hint}</p>
                              <div className="cmpgrid" style={{ gridTemplateColumns: `repeat(${1 + r.reports.filter((x) => x.facts.length).length}, minmax(0, 1fr))` }}>
                                <div>
                                  <h3 className="cmpgrid__head">Drawings</h3>
                                  {r.drawing.length ? r.drawing.map(quote) : <p className="muted">Not stated on the drawings.</p>}
                                </div>
                                {r.reports.filter((x) => x.facts.length).map((x) => (
                                  <div key={x.document}>
                                    <h3 className="cmpgrid__head">{x.date ? `${fmtMonth(x.date)} report` : docs.get(x.document)?.file_name}</h3>
                                    {x.facts.map(quote)}
                                  </div>
                                ))}
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
