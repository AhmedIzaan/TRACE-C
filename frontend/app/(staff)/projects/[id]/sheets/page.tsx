"use client";

import { Search } from "@/components/icons";
import { useMemo, useState } from "react";
import CorrectDialog from "@/components/CorrectDialog";
import EvidenceThumb from "@/components/EvidenceThumb";
import { StepGate } from "@/components/RunStep";
import { Checkbox, ConfidenceTag, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { Sheet } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { describeFlag, sheetFlags } from "@/lib/flags";
import { fmtSealDate, sealFocus, sealsOf, sealWho } from "@/lib/seals";
import { downloadCsv } from "@/lib/export";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

const ORDER = { low: 0, medium: 1, high: 2 } as const;

export default function SheetsPage() {
  const { id, sheets, checked, toggleChecked, steps, needsCheck, sealFlag, refresh, pageById } = useProjectData();
  const [fixing, setFixing] = useState<Sheet | null>(null);
  const viewer = useViewer();
  const [q, setQ] = useState("");

  const { mode, setMode, shown, counts } = useTriage(sheets.data, (s) => `sheet:${s.id}`, needsCheck, checked);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return shown
      .filter((s) => !needle || `${s.number ?? ""} ${s.title ?? ""} ${sheetFlags(s.flags).map((f) => describeFlag(f).text).join(" ")}`.toLowerCase().includes(needle))
      .sort((a, b) => (mode === "todo" ? ORDER[a.confidence] - ORDER[b.confidence] : 0));
  }, [shown, q, mode]);

  const files = new Set((sheets.data ?? []).map((s) => s.file_name));
  const ran = steps.find((s) => s.key === "sheets")?.status === "done";

  const focusOf = (s: Sheet) => sealFocus(s) ?? (s.number_box ? `number:${s.id}` : null);
  const open = (s: Sheet) => viewer.open(s.page_id, { focus: focusOf(s) });
  usePublishQueue(rows.map((s) => ({ id: `sheet:${s.id}`, pageId: s.page_id, focus: focusOf(s) })));

  const exportChecked = () => downloadCsv("checked-sheets.csv", [
    ["Sheet", "Title", "Confidence", "Flags", "File", "Page"],
    ...(sheets.data ?? []).filter((s) => checked.has(`sheet:${s.id}`)).map((s) => [s.number, s.title, s.confidence, s.flags.join("; "), s.file_name, s.page]),
  ]);

  return (
    <div className="page">
      <PageHead title="Sheets"
        sub={sheets.data
          ? `${plural(sheets.data.length, "sheet")} found${files.size > 1 ? ` in ${plural(files.size, "file")}` : ""}. Start with low confidence, flagged sheets and expired seals; open a row to see the number, title and seal boxed on the page.`
          : "The drawing index, one row per sheet."} />

      {sheets.loading && !sheets.data && <TableSkeleton rows={10} cols={6} />}
      {sheets.error && !sheets.data && <LoadError what="sheets" message={sheets.error} onRetry={sheets.reload} />}
      {sheets.data && !sheets.data.length && (ran
        ? <Empty title="No sheets were found">The sheets step finished but found no drawing sheets in the submitted files.</Empty>
        : <StepGate step="sheets" title="Sheets have not been extracted yet">Reads the drawing index, bookmarks and title blocks to list every sheet with its confidence.</StepGate>)}

      {sheets.data && sheets.data.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
            <div className="input-wrap">
              <Search size={16} aria-hidden />
              <input className="input input--search" placeholder="Filter by number, title or flag" aria-label="Filter sheets" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <span className="count-line" aria-live="polite">{plural(rows.length, "sheet")}</span>
          </div>
          <TickNote count={counts.done} onExport={exportChecked} />

          {rows.length === 0 ? (
            <Empty scene={mode === "todo" && !q ? "done" : "search"} title={mode === "todo" && !q ? "Every flagged sheet is checked" : "No sheets match"}>
              {mode === "todo" && !q ? "Switch to All to review the rest." : "Clear the filter or switch the view above."}
            </Empty>
          ) : (
            <div className="tablewrap" onKeyDown={rowKeys}>
              <table className="dt">
                <thead>
                  <tr>
                    <th className="shrink"><span className="sr-only">Checked</span></th>
                    <th className="shrink" data-col="mid"><span className="sr-only">Page</span></th>
                    <th className="shrink">Confidence</th>
                    <th className="shrink">Sheet</th>
                    <th>Title</th>
                    <th className="hide-narrow">Seal</th>
                    <th className="shrink num">Page</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((s, i) => {
                    const done = checked.has(`sheet:${s.id}`);
                    return (
                      <tr key={s.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties}
                        aria-current={viewer.pageId === s.page_id ? "true" : undefined} data-done={done}
                        onClick={() => open(s)}>
                        <td className="shrink keep"><Checkbox hideLabel label={`Mark sheet ${s.number ?? s.page} as checked`} checked={done} onChange={() => toggleChecked(`sheet:${s.id}`)} /></td>
                        <td className="shrink thumbcell" data-col="mid"><EvidenceThumb page={pageById.get(s.page_id)} width={88} height={60} /></td>
                        <td className="keep"><ConfidenceTag level={s.confidence} /></td>
                        <td className="shrink"><Mono>{s.number ?? "–"}</Mono>{s.corrected?.number && <div><Tag tone="blue" title={`Read as ${String(s.corrected.number.old ?? "nothing")}`}>Corrected</Tag></div>}</td>
                        <td>{s.title ?? <span className="muted">Untitled</span>}{s.corrected?.title && <> <Tag tone="blue" title={`Read as ${String(s.corrected.title.old ?? "nothing")}`}>Corrected</Tag></>}
                          {" "}<button className="link-btn rowfix" aria-label={`Correct sheet ${s.number ?? s.page}`} onClick={(e) => { e.stopPropagation(); setFixing(s); }}>Correct</button>
                          {(() => {
                            const flags = sheetFlags(s.flags);
                            return flags.length > 0 && (
                              <div className="cell-flag" title={flags.map((f) => describeFlag(f).text).join(" ")}>
                                {describeFlag(flags[0]).text}{flags.length > 1 ? ` (+${flags.length - 1} more)` : ""}
                              </div>
                            );
                          })()}
                        </td>
                        <td className="hide-narrow">
                          {(() => {
                            const seals = sealsOf(s);
                            if (!seals.length) return s.seal ? <span className="muted">Sealed</span> : <Tag tone="gray">No seal</Tag>;
                            const first = seals[0];
                            return (
                              <div className="sealcell">
                                <span>{sealWho(first)}</span>
                                <span className="helper">
                                  {first.expiry ? `Expires ${fmtSealDate(first.expiry)}` : "No date read"}{seals.length > 1 ? ` · +${seals.length - 1} more` : ""}
                                </span>
                                {(() => {
                                  const flag = sealFlag(s.page_id);
                                  return flag ? <Tag tone={flag.tone === "red" ? "red" : "yellow"}>{flag.status}</Tag> : null;
                                })()}
                              </div>
                            );
                          })()}
                        </td>
                        <td className="num shrink">{files.size > 1 ? `${s.file_name} ` : ""}p. {s.page}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      {fixing && (
        <CorrectDialog projectId={id} target="sheets" rowId={fixing.id} title={`Correct sheet ${fixing.number ?? fixing.page}`} onClose={() => setFixing(null)}
          fields={[{ field: "number", label: "Sheet number", value: fixing.number ?? "" }, { field: "title", label: "Sheet title", value: fixing.title ?? "" }]} inForce={fixing.corrected}
          onDone={() => { setFixing(null); refresh(); }} />
      )}
    </div>
  );
}
