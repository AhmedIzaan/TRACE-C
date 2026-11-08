"use client";

import { Launch } from "@carbon/icons-react";
import { useMemo, useState } from "react";
import { StepGate } from "@/components/RunStep";
import { Checkbox, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { LinkRow, RefStatus } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { citeStatus, ORDERED_REF_STATUS, REF_STATUS, refSentence, refStatus } from "@/lib/refs";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

type Kind = "reference" | "cites";

export default function ReferencesPage() {
  const { links, checked, toggleChecked, sheetByPage, documentById, linkTarget, steps } = useProjectData();
  const viewer = useViewer();
  const [kind, setKind] = useState<Kind>("reference");
  const [status, setStatus] = useState<RefStatus | "all">("all");

  const ofKind = useMemo(() => (links.data ?? []).filter((l) => l.kind === kind), [links.data, kind]);
  const refCount = (links.data ?? []).filter((l) => l.kind === "reference").length;
  const citeCount = (links.data ?? []).filter((l) => l.kind === "cites").length;
  const cite = (l: LinkRow) => citeStatus(l, l.to_document_id ? documentById.get(l.to_document_id) : undefined);
  const todo = (l: LinkRow) => (l.kind === "cites" ? cite(l).todo : REF_STATUS[refStatus(l)].todo);
  const { mode, setMode, shown, counts } = useTriage(ofKind, (l) => `link:${l.id}`, todo, checked);
  const rows = useMemo(
    () => shown.filter((l) => kind === "cites" || status === "all" || refStatus(l) === status)
      .sort((a, b) => (kind === "reference" ? REF_STATUS[refStatus(a)].rank - REF_STATUS[refStatus(b)].rank : Number(todo(a) === false) - Number(todo(b) === false))),
    // todo and cite read the documents map, which changes with the data.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [shown, status, kind, documentById],
  );
  const byStatus = useMemo(() => {
    const m = new Map<RefStatus, number>();
    for (const l of ofKind) m.set(refStatus(l), (m.get(refStatus(l)) ?? 0) + 1);
    return m;
  }, [ofKind]);

  const from = (l: LinkRow) => sheetByPage.get(l.page_id)?.number ?? `p. ${l.page}`;
  const focusOf = (l: LinkRow) => (l.box ? `link:${l.id}` : null);
  const open = (l: LinkRow) => viewer.open(l.page_id, { focus: focusOf(l) });
  usePublishQueue(rows.map((l) => ({ id: `link:${l.id}`, pageId: l.page_id, focus: focusOf(l), exact: true })));

  const sentence = (l: LinkRow) => (l.kind === "cites" ? cite(l).text : refSentence(l, (n) => `p. ${n}`).text);
  const statusLabel = (l: LinkRow) => (l.kind === "cites" ? cite(l).label : REF_STATUS[refStatus(l)].label);
  const exportChecked = () => downloadCsv("checked-links.csv", [
    ["Kind", "From", "Text", "Result", "Status", "File", "Page"],
    ...(links.data ?? []).filter((l) => checked.has(`link:${l.id}`)).map((l) => [l.kind === "cites" ? "Report citation" : "Sheet reference", from(l), l.text, sentence(l), statusLabel(l), l.file_name, l.page]),
  ]);
  const ran = steps.find((s) => s.key === "sheets")?.status === "done";

  return (
    <div className="page">
      <PageHead title="References and citations"
        sub="Every callout that sends you to another sheet or detail, and every note that cites a report. A callout that cannot be matched is reviewer work." />

      {links.loading && !links.data && <TableSkeleton rows={8} cols={5} />}
      {links.error && !links.data && <LoadError what="references" message={links.error} onRetry={links.reload} />}
      {links.data && !links.data.length && (ran
        ? <Empty title="No references were found">The sheets step finished without finding any cross-references.</Empty>
        : <StepGate step="sheets" title="References have not been extracted yet">Finds callouts such as detail and sheet references and the report citations in notes.</StepGate>)}

      {links.data && links.data.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Kind" value={kind} onChange={(k) => { setKind(k); setStatus("all"); }}
              options={[{ value: "reference", label: "Sheet references", count: refCount }, { value: "cites", label: "Report citations", count: citeCount }]} />
            <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
            {kind === "reference" && (
              <select className="select" style={{ width: 220 }} aria-label="Result" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
                <option value="all">Any result</option>
                {ORDERED_REF_STATUS.filter((s) => byStatus.get(s)).map((s) => <option key={s} value={s}>{REF_STATUS[s].label} ({byStatus.get(s)})</option>)}
              </select>
            )}
            <span className="count-line" aria-live="polite">{plural(rows.length, kind === "reference" ? "reference" : "citation")}</span>
          </div>
          <TickNote count={counts.done} onExport={exportChecked} />

          {rows.length === 0 ? (
            <Empty title={mode === "todo" ? "Every link that needed a check is checked" : "Nothing to show"}>
              {mode === "todo" ? "Switch to All to see the ones that landed." : "There are no links of this kind in this view."}
            </Empty>
          ) : (
            <div className="tablewrap" onKeyDown={rowKeys}>
              <table className="dt">
                <thead>
                  <tr>
                    <th className="shrink"><span className="sr-only">Checked</span></th>
                    <th className="shrink">Result</th>
                    <th className="shrink">From</th>
                    <th>{kind === "reference" ? "Callout" : "Cited in the text"}</th>
                    <th>What it means</th>
                    <th className="shrink"><span className="sr-only">Open target</span></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((l, i) => {
                    const target = linkTarget(l);
                    const done = checked.has(`link:${l.id}`);
                    const meta = l.kind === "cites" ? cite(l) : REF_STATUS[refStatus(l)];
                    const sub = l.kind === "cites" ? undefined : refSentence(l, (n) => `p. ${n}`).sub;
                    return (
                      <tr key={l.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                        aria-current={viewer.focus === `link:${l.id}` ? "true" : undefined} onClick={() => open(l)}>
                        <td className="shrink keep"><Checkbox hideLabel label={`Mark ${kind === "cites" ? "citation" : "reference"} on ${from(l)} as checked`} checked={done} onChange={() => toggleChecked(`link:${l.id}`)} /></td>
                        <td className="keep"><Tag tone={meta.tone} icon={meta.icon}>{meta.label}</Tag></td>
                        <td className="shrink"><Mono>{from(l)}</Mono><div className="helper">p. {l.page}</div></td>
                        <td>{kind === "reference" ? <Mono>{l.text}</Mono> : <span className="clip" title={l.text}>{l.text}</span>}</td>
                        <td>{sentence(l)}{sub && <div className="helper">{sub}</div>}</td>
                        <td className="shrink">
                          {target && (
                            <button className="btn btn--ghost btn--sm" onClick={(e) => { e.stopPropagation(); viewer.open(target.pageId, { focus: target.focus }); }}>
                              Open target <Launch size={16} aria-hidden />
                            </button>
                          )}
                        </td>
                      </tr>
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
