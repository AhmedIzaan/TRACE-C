"use client";

import { ChevronRight, Search } from "@/components/icons";
import { useMemo, useState } from "react";
import { StepGate } from "@/components/RunStep";
import { Checkbox, Empty, LoadError, Mono, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { Region, Statement } from "@/lib/api";
import { noteNeedsCheck, useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

const PAD = 4;
const inside = (b: number[] | null, r: number[]) =>
  !!b && b[0] >= r[0] - PAD && b[1] >= r[1] - PAD && b[2] <= r[2] + PAD && b[3] <= r[3] + PAD;

type Missed = { region: Region; read: number; found: number };

function Note({ note, selected, onOpen }: { note: Statement; selected: boolean; onOpen: () => void }) {
  const { checked, toggleChecked } = useProjectData();
  const [more, setMore] = useState(false);
  const long = note.text.length > 260;
  const todo = noteNeedsCheck(note);
  return (
    <div className="note" data-row tabIndex={0} aria-current={selected ? "true" : undefined} onClick={onOpen}>
      <span className="note__num mono">{note.number ?? ""}</span>
      <div>
        <div className="note__text" data-clamp={long && !more}>{note.text}</div>
        {long && <button className="note__more" onClick={(e) => { e.stopPropagation(); setMore(!more); }}>{more ? "Show less" : "Show all"}</button>}
        {(todo || note.info.source === "ocr") && (
          <div className="rowflags" style={{ marginTop: 8 }}>
            {todo && <Tag tone="yellow" title="This wording was read from the image and is not in the page text. Compare it with the sheet.">Not in page text</Tag>}
            {note.info.source === "ocr" && <Tag tone="gray" title="The page is a scan, so the text comes from OCR.">Read by OCR</Tag>}
          </div>
        )}
      </div>
      {todo
        ? <Checkbox hideLabel label={`Mark note ${note.number ?? ""} as checked`.replace("  ", " ")} checked={checked.has(`note:${note.id}`)} onChange={() => toggleChecked(`note:${note.id}`)} />
        : <span />}
    </div>
  );
}

export default function NotesPage() {
  const { notes, regions, sheetByPage, checked, steps } = useProjectData();
  const viewer = useViewer();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Set<string> | "all">(new Set());

  const { mode, setMode, shown, counts } = useTriage(notes.data, (n: Statement) => `note:${n.id}`, noteNeedsCheck, checked);
  const all = notes.data ?? [];

  // Blocks where the sheet read more notes than were kept: something may have been dropped.
  const missedByPage = useMemo(() => {
    const out = new Map<string, Missed[]>();
    const blocks = (regions.data ?? []).filter((r) => r.kind === "notes" && (r.info.notes_read ?? 0) > 0);
    for (const region of blocks) {
      const found = all.filter((n) => n.page_id === region.page_id && inside(n.box, region.box)).length;
      const read = region.info.notes_read ?? 0;
      if (found < read) out.set(region.page_id, [...(out.get(region.page_id) ?? []), { region, read, found }]);
    }
    return out;
  }, [regions.data, all]);

  // sheet (page) -> heading -> notes, in reading order
  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const map = new Map<string, { pageId: string; page: number; file: string; headings: Map<string, Statement[]>; total: number; todo: number }>();
    for (const n of shown) {
      if (needle && !`${n.heading ?? ""} ${n.text}`.toLowerCase().includes(needle)) continue;
      const g = map.get(n.page_id) ?? { pageId: n.page_id, page: n.page, file: n.file_name, headings: new Map(), total: 0, todo: 0 };
      const key = n.heading ?? "";
      g.headings.set(key, [...(g.headings.get(key) ?? []), n]);
      g.total++;
      if (noteNeedsCheck(n)) g.todo++;
      map.set(n.page_id, g);
    }
    // A sheet whose notes block lost notes stays listed even when all its notes are checked.
    if (!needle) for (const [pageId, m] of missedByPage) {
      if (map.has(pageId)) continue;
      const r = m[0].region;
      map.set(pageId, { pageId, page: r.page, file: r.file_name, headings: new Map(), total: 0, todo: 0 });
    }
    return [...map.values()].sort((a, b) => a.page - b.page);
  }, [shown, q, missedByPage]);

  const filtering = mode === "todo" || !!q.trim();
  const isOpen = (id: string) => open === "all" || filtering || open.has(id) || viewer.pageId === id;
  const toggle = (id: string) => setOpen((s) => { const base = s === "all" ? new Set(groups.map((g) => g.pageId)) : new Set(s); if (base.has(id)) base.delete(id); else base.add(id); return base; });
  const ran = steps.find((s) => s.key === "sheets")?.status === "done";

  usePublishQueue(groups.flatMap((g) => [...g.headings.values()].flat())
    .filter(noteNeedsCheck)
    .map((n) => ({ id: `note:${n.id}`, pageId: n.page_id, focus: n.box ? `note:${n.id}` : null, exact: true })));
  const exportChecked = () => downloadCsv("checked-notes.csv", [
    ["Sheet", "Heading", "Note", "Text", "File", "Page"],
    ...all.filter((n) => checked.has(`note:${n.id}`)).map((n) => [sheetByPage.get(n.page_id)?.number ?? "", n.heading ?? "", n.number ?? "", n.text, n.file_name, n.page]),
  ]);

  return (
    <div className="page">
      <PageHead title="Drawing notes"
        sub="Every note printed on the drawings, grouped by sheet and heading. Notes whose wording is not in the page text are marked so you can compare them with the sheet." />

      {notes.loading && !notes.data && <TableSkeleton rows={8} cols={2} />}
      {notes.error && !notes.data && <LoadError what="notes" message={notes.error} onRetry={notes.reload} />}
      {notes.data && !all.length && (ran
        ? <Empty title="No notes were found">The sheets step finished without finding printed notes. If this application has not been re-read yet, run the sheets step again.</Empty>
        : <StepGate step="sheets" title="Notes have not been extracted yet">Reads the general and specific notes on each drawing sheet.</StepGate>)}

      {all.length > 0 && (
        <>
          <div className="tools">
            <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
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

          {counts.all > 0 && <TickNote count={counts.done} onExport={exportChecked} />}

          {groups.length === 0 ? (
            <Empty scene={mode === "todo" && !q ? "done" : "search"} title={mode === "todo" && !q ? "Every note that needed a check is checked" : "No notes match"}>
              {mode === "todo" && !q ? "Switch to All to read every note." : "Clear the filter or switch the view above."}
            </Empty>
          ) : (
            <div className="notegroup" onKeyDown={rowKeys}>
              {groups.map((g) => {
                const sheet = sheetByPage.get(g.pageId);
                const expanded = isOpen(g.pageId);
                const missed = missedByPage.get(g.pageId) ?? [];
                const missedN = missed.reduce((n, m) => n + (m.read - m.found), 0);
                return (
                  <div key={g.pageId}>
                    <button className="notegroup__head" aria-expanded={expanded} onClick={() => toggle(g.pageId)}>
                      <ChevronRight size={16} aria-hidden />
                      <span className="notegroup__title">
                        {sheet?.number ? <><Mono>{sheet.number}</Mono> {sheet.title}</> : `${g.file}, p. ${g.page}`}
                      </span>
                      {g.todo > 0 && <Tag tone="yellow">{g.todo} to check</Tag>}
                      {missedN > 0 && <Tag tone="red" title="The sheet read found more notes in a block than are listed here.">{missedN} possibly missed</Tag>}
                      <span className="helper">{plural(g.total, "note")}</span>
                    </button>
                    <div className="notegroup__body" data-open={expanded}>
                      <div>
                        {missed.length > 0 && (
                          <ul className="missed">
                            {missed.map((m) => (
                              <li key={m.region.id}>
                                <button className="btn btn--ghost btn--sm" onClick={() => viewer.open(g.pageId, { focus: `view:${m.region.id}` })}>
                                  {m.region.label || "Notes block"}: read {m.read}, listed {m.found}
                                </button>
                              </li>
                            ))}
                          </ul>
                        )}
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
