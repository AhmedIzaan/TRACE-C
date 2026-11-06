"use client";

import { Checkmark, Search } from "@carbon/icons-react";
import { useMemo, useState } from "react";
import { StepGate } from "@/components/RunStep";
import { Checkbox, ConfidenceTag, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { Sheet } from "@/lib/api";
import { needsCheck, useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

const ORDER = { low: 0, medium: 1, high: 2 } as const;

export default function SheetsPage() {
  const { sheets, checked, toggleChecked, steps } = useProjectData();
  const viewer = useViewer();
  const [q, setQ] = useState("");
  const [level, setLevel] = useState<"any" | "low" | "medium" | "high">("any");

  const { mode, setMode, shown, counts } = useTriage(sheets.data, (s) => `sheet:${s.id}`, needsCheck, checked);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return shown
      .filter((s) => level === "any" || s.confidence === level)
      .filter((s) => !needle || `${s.number ?? ""} ${s.title ?? ""} ${s.flags.join(" ")}`.toLowerCase().includes(needle))
      .sort((a, b) => (mode === "todo" ? ORDER[a.confidence] - ORDER[b.confidence] : 0));
  }, [shown, q, level, mode]);

  const files = new Set((sheets.data ?? []).map((s) => s.file_name));
  const ran = steps.find((s) => s.key === "sheets")?.status === "done";

  const focusOf = (s: Sheet) => (s.seal_box ? `seal:${s.page_id}` : s.number_box ? `number:${s.id}` : null);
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
          ? `${plural(sheets.data.length, "sheet")} found${files.size > 1 ? ` in ${plural(files.size, "file")}` : ""}. Start with low and medium confidence and anything flagged; open a row to see the sheet number, title and seal boxed on the page.`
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
            <select className="select" style={{ width: 200 }} aria-label="Confidence" value={level} onChange={(e) => setLevel(e.target.value as typeof level)}>
              <option value="any">Any confidence</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </select>
            <span className="count-line" aria-live="polite">{plural(rows.length, "sheet")}</span>
          </div>
          <TickNote count={counts.done} onExport={exportChecked} />

          {rows.length === 0 ? (
            <Empty title={mode === "todo" && !q && level === "any" ? "Every flagged sheet is checked" : "No sheets match"}>
              {mode === "todo" && !q && level === "any" ? "Switch to All to review the rest." : "Clear the filter or switch the view above."}
            </Empty>
          ) : (
            <div className="tablewrap" onKeyDown={rowKeys}>
              <table className="dt">
                <thead>
                  <tr>
                    <th className="shrink"><span className="sr-only">Checked</span></th>
                    <th className="shrink">Confidence</th>
                    <th className="shrink">Sheet</th>
                    <th>Title</th>
                    <th className="shrink hide-narrow">Seal</th>
                    <th className="hide-narrow">Flags</th>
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
                        <td className="keep"><ConfidenceTag level={s.confidence} /></td>
                        <td className="shrink"><Mono>{s.number ?? "–"}</Mono></td>
                        <td>{s.title ?? <span className="muted">Untitled</span>}
                          {s.flags.length > 0 && <div className="cell-flag">{s.flags[0]}{s.flags.length > 1 ? ` (+${s.flags.length - 1})` : ""}</div>}
                        </td>
                        <td className="hide-narrow">
                          {s.seal
                            ? <span className="seal-ok" title="A seal was found"><Checkmark size={16} aria-hidden /><span className="sr-only">Sealed</span></span>
                            : <Tag tone="gray">No seal</Tag>}
                        </td>
                        <td className="hide-narrow">
                          {s.flags.length > 0 && (
                            <div className="rowflags">
                              <span className="clip" title={s.flags.join("\n")}>{s.flags[0]}</span>
                              {s.flags.length > 1 && <Tag tone="yellow">+{s.flags.length - 1}</Tag>}
                            </div>
                          )}
                        </td>
                        <td className="num shrink">{files.size > 1 ? `${s.file_name} ` : ""}{s.page}</td>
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
