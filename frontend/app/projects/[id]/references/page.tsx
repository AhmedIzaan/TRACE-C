"use client";

import { Launch } from "@carbon/icons-react";
import { useMemo, useState } from "react";
import { StepGate } from "@/components/RunStep";
import { Checkbox, Empty, LoadError, Mono, PageHead, Resolved, Segmented, TableSkeleton, TickNote } from "@/components/ui";
import { LinkRow } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

type Kind = "reference" | "cites";

export default function ReferencesPage() {
  const { links, checked, toggleChecked, sheetByPage, documentById, pageIdAt, steps } = useProjectData();
  const viewer = useViewer();
  const [kind, setKind] = useState<Kind>("reference");

  const ofKind = useMemo(() => (links.data ?? []).filter((l) => l.kind === kind), [links.data, kind]);
  const refCount = (links.data ?? []).filter((l) => l.kind === "reference").length;
  const citeCount = (links.data ?? []).filter((l) => l.kind === "cites").length;
  const { mode, setMode, shown, counts } = useTriage(ofKind, (l) => `link:${l.id}`, (l) => !l.resolved, checked);
  const rows = useMemo(() => [...shown].sort((a, b) => Number(a.resolved) - Number(b.resolved)), [shown]);

  const from = (l: LinkRow) => sheetByPage.get(l.page_id)?.number ?? `p. ${l.page}`;
  const targetPage = (l: LinkRow) => {
    if (l.kind === "reference") return l.to_page ? pageIdAt(l.to_file ?? l.file_name, l.to_page) : undefined;
    const doc = l.to_document_id ? documentById.get(l.to_document_id) : undefined;
    return doc ? pageIdAt(doc.file_name, doc.first_page) : undefined;
  };
  const focusOf = (l: LinkRow) => (l.box ? `link:${l.id}` : null);
  const open = (l: LinkRow) => viewer.open(l.page_id, { focus: focusOf(l) });
  usePublishQueue(rows.map((l) => ({ id: `link:${l.id}`, pageId: l.page_id, focus: focusOf(l), exact: true })));

  const exportChecked = () => downloadCsv("checked-links.csv", [
    ["Kind", "From", "Text", "Target", "Resolved", "File", "Page"],
    ...(links.data ?? []).filter((l) => checked.has(`link:${l.id}`)).map((l) => [l.kind === "cites" ? "Report citation" : "Sheet reference", from(l), l.text, l.target ?? "", l.resolved ? "yes" : "no", l.file_name, l.page]),
  ]);
  const ran = steps.find((s) => s.key === "sheets")?.status === "done";

  return (
    <div className="page">
      <PageHead title="References and citations"
        sub="Sheet-to-sheet references and the notes or report entries that cite another report. A link that points nowhere is reviewer work." />

      {links.loading && !links.data && <TableSkeleton rows={8} cols={5} />}
      {links.error && !links.data && <LoadError what="references" message={links.error} onRetry={links.reload} />}
      {links.data && !links.data.length && (ran
        ? <Empty title="No references were found">The sheets step finished without finding any cross-references.</Empty>
        : <StepGate step="sheets" title="References have not been extracted yet">Finds callouts such as detail and sheet references and the report citations in notes.</StepGate>)}

      {links.data && links.data.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Kind" value={kind} onChange={(k) => setKind(k)}
              options={[{ value: "reference", label: "Sheet references", count: refCount }, { value: "cites", label: "Report citations", count: citeCount }]} />
            <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
            <span className="count-line" aria-live="polite">{plural(rows.length, kind === "reference" ? "reference" : "citation")}</span>
          </div>
          <TickNote count={counts.done} onExport={exportChecked} />

          {rows.length === 0 ? (
            <Empty title={mode === "todo" ? "Every unresolved link is checked" : "Nothing to show"}>
              {mode === "todo" ? "Switch to All to see the resolved ones." : "There are no links of this kind in this view."}
            </Empty>
          ) : (
            <div className="tablewrap" onKeyDown={rowKeys}>
              <table className="dt">
                <thead>
                  <tr>
                    <th className="shrink"><span className="sr-only">Checked</span></th>
                    <th className="shrink">Status</th>
                    <th className="shrink">From</th>
                    {kind === "reference" ? <><th>Reference</th><th>Points to</th></> : <><th>Cited in the text</th><th>Cited report</th></>}
                    <th className="shrink"><span className="sr-only">Open target</span></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((l, i) => {
                    const target = targetPage(l);
                    const done = checked.has(`link:${l.id}`);
                    const cited = l.to_document_id ? documentById.get(l.to_document_id) : undefined;
                    const parsed = l.parsed as { date?: string | null; numbers?: string[] };
                    return (
                      <tr key={l.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                        aria-current={viewer.focus === `link:${l.id}` ? "true" : undefined} onClick={() => open(l)}>
                        <td className="shrink keep"><Checkbox hideLabel label={`Mark ${kind === "cites" ? "citation" : "reference"} on ${from(l)} as checked`} checked={done} onChange={() => toggleChecked(`link:${l.id}`)} /></td>
                        <td className="keep"><Resolved ok={l.resolved} /></td>
                        <td className="shrink"><Mono>{from(l)}</Mono><div className="helper">{l.file_name} p. {l.page}</div></td>
                        {kind === "reference" ? (
                          <>
                            <td><Mono>{l.text}</Mono></td>
                            <td>
                              {l.target ? <Mono>{l.target}{l.detail ? ` · detail ${l.detail}` : ""}</Mono> : <span className="muted">–</span>}
                              <div className="helper">{l.resolved && l.to_page ? `on page ${l.to_page}` : "no matching sheet"}</div>
                            </td>
                          </>
                        ) : (
                          <>
                            <td><span className="clip" title={l.text}>{l.text}</span></td>
                            <td>
                              {cited ? <>{cited.firm ?? cited.title ?? cited.file_name}{cited.date ? `, ${cited.date}` : ""}<div className="helper">{cited.file_name}</div></>
                                : <><span className="muted">Not in this submission</span>
                                  {(parsed.numbers?.length || parsed.date) ? <div className="helper">{[parsed.numbers?.join(", "), parsed.date].filter(Boolean).join(" · ")}</div> : null}</>}
                            </td>
                          </>
                        )}
                        <td className="shrink">
                          {target && (
                            <button className="btn btn--ghost btn--sm" onClick={(e) => { e.stopPropagation(); viewer.open(target); }}>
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
