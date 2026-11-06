"use client";

import { ChevronRight, Search } from "@carbon/icons-react";
import { useMemo, useState } from "react";
import { StepGate } from "@/components/RunStep";
import { Checkbox, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { Statement } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

type Mode = "all" | "inferred";

function Note({ note, selected, onOpen }: { note: Statement; selected: boolean; onOpen: () => void }) {
  const { checked, toggleChecked } = useProjectData();
  const [more, setMore] = useState(false);
  const long = note.text.length > 260;
  const byVision = note.info.labels_by === "vision";
  return (
    <div className="note" data-row tabIndex={0} aria-current={selected ? "true" : undefined} onClick={onOpen}>
      <span className="note__num mono">{note.number ?? ""}</span>
      <div>
        <div className="note__text" data-clamp={long && !more}>{note.text}</div>
        {long && <button className="note__more" onClick={(e) => { e.stopPropagation(); setMore(!more); }}>{more ? "Show less" : "Show all"}</button>}
        {(note.info.inferred || byVision) && (
          <div className="rowflags" style={{ marginTop: 8 }}>
            {note.info.inferred && <Tag tone="yellow">Label inferred</Tag>}
            {byVision && <Tag tone="blue">Label read by vision</Tag>}
          </div>
        )}
      </div>
      {note.info.inferred
        ? <Checkbox hideLabel label={`Mark the label of note ${note.number ?? ""} as checked`.replace("  ", " ")} checked={checked.has(`note:${note.id}`)} onChange={() => toggleChecked(`note:${note.id}`)} />
        : <span />}
    </div>
  );
}

export default function NotesPage() {
  const { notes, sheetByPage, steps } = useProjectData();
  const viewer = useViewer();
  const [mode, setMode] = useState<Mode>("all");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Set<string> | "all">(new Set());

  const all = notes.data ?? [];
  const inferred = all.filter((n) => n.info.inferred).length;

  // sheet (page) -> heading -> notes, in reading order
  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const map = new Map<string, { pageId: string; page: number; file: string; headings: Map<string, Statement[]>; total: number; inferred: number }>();
    for (const n of notes.data ?? []) {
      if (mode === "inferred" && !n.info.inferred) continue;
      if (needle && !`${n.heading ?? ""} ${n.text}`.toLowerCase().includes(needle)) continue;
      const g = map.get(n.page_id) ?? { pageId: n.page_id, page: n.page, file: n.file_name, headings: new Map(), total: 0, inferred: 0 };
      const key = n.heading ?? "";
      g.headings.set(key, [...(g.headings.get(key) ?? []), n]);
      g.total++;
      if (n.info.inferred) g.inferred++;
      map.set(n.page_id, g);
    }
    return [...map.values()];
  }, [notes.data, mode, q]);

  const filtering = mode === "inferred" || !!q.trim();
  const isOpen = (id: string) => open === "all" || filtering || open.has(id) || viewer.pageId === id;
  const toggle = (id: string) => setOpen((s) => { const base = s === "all" ? new Set(groups.map((g) => g.pageId)) : new Set(s); if (base.has(id)) base.delete(id); else base.add(id); return base; });
  const ran = steps.find((s) => s.key === "sheets")?.status === "done";
  const { checked } = useProjectData();

  // Only inferred labels are tickable, so the queue is the inferred notes in view.
  usePublishQueue(groups.flatMap((g) => [...g.headings.values()].flat())
    .filter((n) => n.info.inferred)
    .map((n) => ({ id: `note:${n.id}`, pageId: n.page_id, focus: n.box ? `note:${n.id}` : null, exact: true })));
  const exportChecked = () => downloadCsv("checked-notes.csv", [
    ["Sheet", "Heading", "Note", "Text", "File", "Page"],
    ...all.filter((n) => checked.has(`note:${n.id}`)).map((n) => [sheetByPage.get(n.page_id)?.number ?? "", n.heading ?? "", n.number ?? "", n.text, n.file_name, n.page]),
  ]);
  const tickedCount = all.filter((n) => checked.has(`note:${n.id}`)).length;

  return (
    <div className="page">
      <PageHead title="Notes"
        sub="Every note printed on the drawings, grouped by sheet and heading. Notes whose numbering the system had to infer are marked so you can check them against the page." />

      {notes.loading && !notes.data && <TableSkeleton rows={8} cols={2} />}
      {notes.error && !notes.data && <LoadError what="notes" message={notes.error} onRetry={notes.reload} />}
      {notes.data && !all.length && (ran
        ? <Empty title="No notes were found">The sheets step finished without finding printed notes.</Empty>
        : <StepGate step="sheets" title="Notes have not been extracted yet">Reads the general and specific notes on each drawing sheet.</StepGate>)}

      {all.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Show" value={mode} onChange={setMode}
              options={[{ value: "all", label: "All notes", count: all.length }, { value: "inferred", label: "Labels inferred", count: inferred }]} />
            <div className="input-wrap">
              <Search size={16} aria-hidden />
              <input className="input input--search" placeholder="Filter note text or heading" aria-label="Filter notes" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            {!filtering && (
              <>
                <button className="btn btn--ghost btn--sm" onClick={() => setOpen("all")}>Expand all</button>
                <button className="btn btn--ghost btn--sm" onClick={() => setOpen(new Set())}>Collapse all</button>
              </>
            )}
            <span className="count-line" aria-live="polite">{plural(groups.reduce((n, g) => n + g.total, 0), "note")} on {plural(groups.length, "sheet")}</span>
          </div>

          {inferred > 0 && <TickNote count={tickedCount} onExport={exportChecked} />}

          {groups.length === 0 ? <Empty title="No notes match">Clear the filter to see every note.</Empty> : (
            <div className="notegroup" onKeyDown={rowKeys}>
              {groups.map((g) => {
                const sheet = sheetByPage.get(g.pageId);
                const expanded = isOpen(g.pageId);
                return (
                  <div key={g.pageId}>
                    <button className="notegroup__head" aria-expanded={expanded} onClick={() => toggle(g.pageId)}>
                      <ChevronRight size={16} aria-hidden />
                      <span className="notegroup__title">
                        {sheet?.number ? <><Mono>{sheet.number}</Mono> {sheet.title}</> : `${g.file}, page ${g.page}`}
                      </span>
                      {g.inferred > 0 && <Tag tone="yellow">{g.inferred} inferred</Tag>}
                      <span className="helper">{plural(g.total, "note")}</span>
                    </button>
                    <div className="notegroup__body" data-open={expanded}>
                      <div>
                        {[...g.headings.entries()].map(([heading, list]) => (
                          <div key={heading}>
                            {heading && <div className="heading">{heading}</div>}
                            {list.map((n) => (
                              <Note key={n.id} note={n} selected={viewer.focus === `note:${n.id}`}
                                onOpen={() => viewer.open(n.page_id, { focus: n.box ? `note:${n.id}` : null })} />
                            ))}
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
