"use client";

import { ChevronRight, Search } from "@/components/icons";
import { useMemo, useState } from "react";
import { StepGate } from "@/components/RunStep";
import { Empty, LoadError, Mono, PageHead, TableSkeleton, Tabs, Tag } from "@/components/ui";
import { DocumentRow, LinkRow } from "@/lib/api";
import { SectionRow, useProjectData } from "@/lib/data";
import { citeStatus } from "@/lib/refs";
import { fmtDate, kindLabel, pageRange, plural } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

type Node = SectionRow & { depth: number; hasKids: boolean };

/** Flatten the parent_id tree into reading order, with depth and whether a row has children. */
function flatten(sections: SectionRow[]): Node[] {
  const byId = new Map(sections.map((s) => [s.id, s]));
  const kids = new Set(sections.map((s) => s.parent_id).filter(Boolean) as string[]);
  const depthOf = (s: SectionRow): number => { let d = 0; for (let p = s.parent_id && byId.get(s.parent_id); p; p = p.parent_id ? byId.get(p.parent_id) : undefined) d++; return d; };
  return [...sections].sort((a, b) => a.order - b.order).map((s) => ({ ...s, depth: depthOf(s), hasKids: kids.has(s.id) }));
}

function Citations({ doc, links }: { doc: DocumentRow; links: LinkRow[] }) {
  const { documentById, sheetByPage } = useProjectData();
  const viewer = useViewer();
  const cites = links.filter((l) => l.kind === "cites");
  const citedBy = cites.filter((l) => l.to_document_id === doc.id);
  const makes = cites.filter((l) => l.file_name === doc.file_name && l.page >= doc.first_page && l.page <= doc.last_page);
  if (!citedBy.length && !makes.length) return null;
  const row = (l: LinkRow, text: string) => (
    <li key={l.id}>
      <button className="cite" onClick={() => viewer.open(l.page_id, { focus: l.box ? `link:${l.id}` : null })}>
        <span className="mono cite__where" title={l.file_name}>{sheetByPage.get(l.page_id)?.number ?? l.file_name}</span>
        <span className="cite__text">{text}</span>
        <span className="helper">p. {l.page}</span>
      </button>
    </li>
  );
  const clip = (t: string) => (t.length > 150 ? `${t.slice(0, 150).trimEnd()}…` : t);
  return (
    <div className="cites">
      {citedBy.length > 0 && (
        <section>
          <h3 className="cites__head">Cited by <span className="helper">{citedBy.length}</span></h3>
          <ul className="cites__list">{citedBy.map((l) => row(l, clip(l.text)))}</ul>
        </section>
      )}
      {makes.length > 0 && (
        <section>
          <h3 className="cites__head">Cites other reports <span className="helper">{makes.length}</span></h3>
          <ul className="cites__list">
            {makes.map((l) => {
              const meta = citeStatus(l, l.to_document_id ? documentById.get(l.to_document_id) : undefined);
              return row(l, `${meta.label}. ${meta.text}`);
            })}
          </ul>
        </section>
      )}
    </div>
  );
}

const reportLabel = (d: DocumentRow) => d.firm || d.title || d.file_name;

export default function ReportsPage() {
  const { documents, sections, links, steps } = useProjectData();
  const viewer = useViewer();
  const reports = (documents.data ?? []).filter((d) => d.kind !== "drawing_set");
  const [pick, setPick] = useState<string | null>(null);
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const [q, setQ] = useState("");

  const doc = reports.find((d) => d.id === pick) ?? reports[0];
  const nodes = useMemo(() => flatten((sections.data ?? []).filter((s) => s.document_id === doc?.id)), [sections.data, doc?.id]);
  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);

  const needle = q.trim().toLowerCase();
  const visible = nodes.filter((n) => {
    if (needle) return `${n.number ?? ""} ${n.title}`.toLowerCase().includes(needle);
    for (let p = n.parent_id && byId.get(n.parent_id); p; p = p.parent_id ? byId.get(p.parent_id) : undefined) if (closed.has(p.id)) return false;
    return true;
  });
  const toggle = (id: string) => setClosed((s) => { const next = new Set(s); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const ran = steps.find((s) => s.key === "reports")?.status === "done";
  const loadingDocs = documents.loading && !documents.data;

  const labels = reports.map((d) => ({ value: d.id, label: `${reportLabel(d)}${d.date ? ` ${d.date.slice(0, 4)}` : ""}` }));

  return (
    <div className="page">
      <PageHead title="Report outlines"
        sub="The outline of each geotechnical report. Open a heading to see it boxed on its page." />

      {loadingDocs && <TableSkeleton rows={10} cols={2} />}
      {documents.error && !documents.data && <LoadError what="reports" message={documents.error} onRetry={documents.reload} />}
      {documents.data && reports.length === 0 && (
        <Empty title="No reports in this submission">Add a geotechnical report on the Files page; its outline appears here once the files are processed.</Empty>
      )}

      {doc && (
        <div className="reports">
          {reports.length > 1 && (
            <Tabs label="Report" value={doc.id} onChange={(v) => { setPick(v); setQ(""); }} options={labels} />
          )}
          <div>
            <h2 className="section__title" style={{ marginBottom: 8, textWrap: "balance", maxWidth: "60ch" }}>{doc.title ?? doc.file_name}</h2>
            <div className="doc-meta">
              <span>{kindLabel(doc.kind)}</span>
              {doc.firm && <span><b>{doc.firm}</b></span>}
              {doc.date && <span>{fmtDate(doc.date)}</span>}
              {doc.number && <span>No. <Mono>{doc.number}</Mono></span>}
              <span>{doc.file_name}, {pageRange(doc.first_page, doc.last_page)}</span>
            </div>
            {doc.parts.length > 0 && (
              <ul className="parts" style={{ marginTop: 8 }}>
                {doc.parts.map((p, i) => <li key={i}><Tag>{kindLabel(p.kind)} {pageRange(p.first_page, p.last_page)}</Tag></li>)}
              </ul>
            )}
          </div>

          <Citations doc={doc} links={links.data ?? []} />

          {sections.loading && !sections.data && <TableSkeleton rows={8} cols={2} />}
          {sections.data && nodes.length === 0 && (ran
            ? <Empty title="No headings were found in this report">The step finished but the outline came back empty. Check the report on its pages with Search.</Empty>
            : <StepGate step="reports" title="Report outlines have not been extracted yet">Finds each report&apos;s numbered and styled headings and the other reports it cites.</StepGate>)}

          {nodes.length > 0 && (
            <div>
              <div className="tools">
                <div className="input-wrap">
                  <Search size={16} aria-hidden />
                  <input className="input input--search" placeholder="Filter headings" aria-label="Filter headings" value={q} onChange={(e) => setQ(e.target.value)} />
                </div>
                {nodes.some((n) => n.hasKids) && (
                  <>
                    <button className="btn btn--ghost btn--sm" onClick={() => setClosed(new Set(nodes.filter((n) => n.hasKids).map((n) => n.id)))}>Collapse all</button>
                    <button className="btn btn--ghost btn--sm" onClick={() => setClosed(new Set())}>Expand all</button>
                  </>
                )}
                <span className="count-line">{plural(visible.length, "heading")}</span>
              </div>
              <ul className="outline" onKeyDown={rowKeys}>
                {visible.map((n, i) => (
                  <li key={n.id} className="outline__row" data-level={n.depth + 1} aria-current={viewer.focus === `section:${n.id}` ? "true" : undefined}
                    style={{ "--i": i, paddingLeft: needle ? 0 : n.depth * 24 } as React.CSSProperties}>
                    {n.hasKids && !needle
                      ? <button className="outline__twist" aria-expanded={!closed.has(n.id)} aria-label={`${closed.has(n.id) ? "Expand" : "Collapse"} ${n.title}`} onClick={() => toggle(n.id)}><ChevronRight size={16} /></button>
                      : <span className="outline__spacer" />}
                    <button className="outline__main" data-row
                      onClick={() => viewer.open(n.page_id, { focus: `section:${n.id}` })}>
                      <span className="outline__num mono">{n.number ?? ""}</span>
                      <span className="outline__title">{n.title}</span>
                      <span className="outline__page">{pageRange(n.page, n.last_page)}</span>
                    </button>
                  </li>
                ))}
              </ul>
              {visible.length === 0 && <Empty title="No headings match">Clear the filter to see the full outline.</Empty>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
