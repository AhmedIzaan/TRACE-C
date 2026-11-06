"use client";

import { ArrowRight, CheckmarkFilled, ErrorFilled, InformationFilled, Play, Renew, WarningAltFilled } from "@carbon/icons-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import FilesPanel from "@/components/FilesPanel";
import { Empty, Mono, PageHead, Skeleton, StatusTag, Tag } from "@/components/ui";
import { api, StepKey } from "@/lib/api";
import { needsCheck, StepState, useProjectData } from "@/lib/data";
import { fmtBytes, fmtDate, fmtDateTime, kindLabel, pageRange, plural } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

const STEP_NOTE: Record<StepKey, string> = {
  pages: "Reads every page again. OCR on scanned sets can take several minutes.",
  documents: "Re-finds the documents in each file. Quick, and replaces the document list.",
  sheets: "Re-reads sheet numbers and titles. This may use vision-model calls.",
  reports: "Rebuilds every report outline and citation list. Quick.",
};

// Plain names for the counts a step reports; anything unknown falls back to its key.
const STAT_LABEL: Record<string, string> = {
  files: "files", pages: "pages", blocks: "text blocks", ocr_full: "pages read by OCR", ocr_words: "OCR words kept",
  ocr_dropped_lines: "weak OCR lines dropped", unread_areas: "unread areas", pages_with_unread: "pages with unread text",
  pages_with_notes: "pages with notes", documents: "documents", parts: "document parts", flags: "flags",
  sheets: "sheets", notes: "notes", seals: "seals", flagged: "sheets flagged", resolved: "references resolved",
  reports: "reports", sections: "sections", citations: "citations", cited_found: "cited reports found",
};
const humanize = (key: string) => STAT_LABEL[key] ?? key.replace(/_/g, " ");

/** One line per extraction step: status, what it found, when, and a Re-run. */
function StepRow({ step }: { step: StepState }) {
  const { id, project, busy, refresh } = useProjectData();
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  const facts = Object.entries(step.summary ?? {}).filter(([k, v]) => typeof v === "number" && k !== "seconds").slice(0, 4);
  const can = !!project.data?.intake.can_extract && !busy;

  const run = () => {
    setConfirm(false);
    setError("");
    api.extract(id, [step.key]).then(refresh).catch((e) => setError(e.message));
  };

  return (
    <li className="stepstrip__row" data-status={step.status}>
      <StatusTag status={step.status} />
      <div className="stepstrip__name">{step.label}</div>
      <div className="stepstrip__facts">
        {facts.map(([k, v]) => <span key={k}><b>{(v as number).toLocaleString()}</b> {humanize(k)}</span>)}
        {step.status === "idle" && <span>Not run yet.</span>}
        {step.status === "failed" && <span style={{ color: "var(--red-ink)" }}>{step.error || "The worker reported an error."}</span>}
        {error && <span style={{ color: "var(--red-ink)" }}>{error}</span>}
      </div>
      <div className="stepstrip__at">{step.at && step.status !== "idle" ? fmtDateTime(step.at) : ""}</div>
      <button className="btn btn--tertiary btn--sm" disabled={!can || confirm}
        onClick={() => (STEP_NOTE[step.key] && step.status === "done" ? setConfirm(true) : run())}>
        {step.status === "idle" ? "Run" : "Re-run"} {step.status === "idle" ? <Play size={16} aria-hidden /> : <Renew size={16} aria-hidden />}
      </button>
      {confirm && (
        <div className="stepstrip__confirm">
          <span className="helper">{STEP_NOTE[step.key]}</span>
          <button className="btn btn--primary btn--sm" onClick={run}>Re-run</button>
          <button className="btn btn--ghost btn--sm" onClick={() => setConfirm(false)}>Cancel</button>
        </div>
      )}
      {(step.status === "running" || step.status === "queued") && (
        <div className="step__bar" data-indeterminate={!step.progress}><i style={{ transform: `scaleX(${step.progress ?? 0})` }} /></div>
      )}
    </li>
  );
}

type Item = { key: string; sev: "red" | "yellow" | "gray"; text: string; sub?: string; count: number; href?: string; onClick?: () => void };

export default function OverviewPage() {
  const data = useProjectData();
  const { id, project, documents, sheets, links, notes, pages, steps, checked, pageIdAt } = data;
  const viewer = useViewer();
  const router = useRouter();
  const p = project.data;

  const anyDone = steps.some((s) => s.status === "done");
  const base = `/projects/${id}`;

  // ---- the review queue: what the system is unsure about, worst first ----
  const items: Item[] = [];
  if (sheets.data) {
    const todo = sheets.data.filter((s) => needsCheck(s) && !checked.has(`sheet:${s.id}`));
    const low = todo.filter((s) => s.confidence === "low").length;
    const medium = todo.filter((s) => s.confidence === "medium").length;
    const flagged = todo.filter((s) => s.flags.length).length;
    if (todo.length) items.push({ key: "sheets", sev: low ? "red" : "yellow", count: todo.length, href: `${base}/sheets`,
      text: `${plural(todo.length, "sheet")} to check`, sub: [low && `${low} low confidence`, medium && `${medium} medium`, flagged && `${flagged} flagged`].filter(Boolean).join(", ") });
  }
  if (links.data) {
    const refs = links.data.filter((l) => l.kind === "reference" && !l.resolved && !checked.has(`link:${l.id}`)).length;
    const cites = links.data.filter((l) => l.kind === "cites" && !l.resolved && !checked.has(`link:${l.id}`)).length;
    if (refs) items.push({ key: "refs", sev: "red", count: refs, href: `${base}/references`, text: `${plural(refs, "sheet reference")} point nowhere`, sub: "The target sheet was not found in the set." });
    if (cites) items.push({ key: "cites", sev: "yellow", count: cites, href: `${base}/references`, text: `${plural(cites, "report citation")} not matched`, sub: "The cited report is not in this submission." });
  }
  if (notes.data) {
    const n = notes.data.filter((x) => x.info.inferred && !checked.has(`note:${x.id}`)).length;
    if (n) items.push({ key: "notes", sev: "yellow", count: n, href: `${base}/notes`, text: `${plural(n, "note")} with inferred labels`, sub: "Numbering was inferred, not printed. Compare with the page." });
  }
  const flaggedDocs = (documents.data ?? []).filter((d) => d.flags.length);
  if (flaggedDocs.length) items.push({ key: "docs", sev: "yellow", count: flaggedDocs.length, href: "#documents", text: `${plural(flaggedDocs.length, "document")} flagged`, sub: flaggedDocs.flatMap((d) => d.flags).slice(0, 2).join("; ") });
  const unread = (pages.data ?? []).filter((pg) => pg.unread.length);
  if (unread.length) items.push({ key: "unread", sev: "gray", count: unread.length, text: `${plural(unread.length, "page")} with text OCR could not read`,
    sub: "Open the first to see the areas marked on the page.", onClick: () => viewer.open(unread[0].id, { focus: "unread:0" }) });
  const filesNotOk = (p?.files ?? []).filter((f) => f.status === "warnings" || f.status === "blocked");
  if (filesNotOk.length) items.push({ key: "intake", sev: filesNotOk.some((f) => f.status === "blocked") ? "red" : "yellow", count: filesNotOk.length, href: "#files", text: `${plural(filesNotOk.length, "file")} with intake warnings`, sub: "Checks run when the files were uploaded." });

  // Everything the system is unsure about, ticked or not, so progress can be shown.
  const tracked = [
    ...(sheets.data ?? []).filter(needsCheck).map((x) => `sheet:${x.id}`),
    ...(links.data ?? []).filter((l) => !l.resolved).map((l) => `link:${l.id}`),
    ...(notes.data ?? []).filter((n) => n.info.inferred).map((n) => `note:${n.id}`),
  ];
  const ticked = tracked.filter((k) => checked.has(k)).length;
  const order = { low: 0, medium: 1, high: 2 } as const;
  const firstSheet = [...(sheets.data ?? [])].filter((x) => needsCheck(x) && !checked.has(`sheet:${x.id}`)).sort((a, b) => order[a.confidence] - order[b.confidence])[0];
  const firstLink = (links.data ?? []).find((l) => !l.resolved && !checked.has(`link:${l.id}`));
  const firstNote = (notes.data ?? []).find((n) => n.info.inferred && !checked.has(`note:${n.id}`));
  const startReviewing = () => {
    if (firstSheet) router.push(`${base}/sheets?p=${firstSheet.page_id}&f=${firstSheet.seal_box ? `seal:${firstSheet.page_id}` : firstSheet.number_box ? `number:${firstSheet.id}` : ""}`);
    else if (firstLink) router.push(`${base}/references?p=${firstLink.page_id}${firstLink.box ? `&f=link:${firstLink.id}` : ""}`);
    else if (firstNote) router.push(`${base}/notes?p=${firstNote.page_id}${firstNote.box ? `&f=note:${firstNote.id}` : ""}`);
  };

  const loadedAll = sheets.data && links.data && notes.data && documents.data;
  const Sev = { red: ErrorFilled, yellow: WarningAltFilled, gray: InformationFilled };

  const subline = p && [
    p.address, p.parcel && `APN ${p.parcel}`, p.jurisdiction,
    p.submission_type === "resubmittal" ? `Resubmittal, cycle ${p.cycle}` : "Initial submission",
    p.permit_numbers?.length ? `Permit ${p.permit_numbers.join(", ")}` : null,
  ].filter(Boolean).join(" · ");

  const queue = (
    <section className="section" key="queue" style={{ marginTop: 0 }}>
      <div className="section__head"><h2 className="section__title">To check</h2></div>
      {loadedAll && tracked.length > 0 && ticked < tracked.length && (
        <div className="startbar">
          <div className="startbar__text">
            <span>{ticked} of {tracked.length} items checked</span>
            <div className="progress" role="progressbar" aria-label="Review progress" aria-valuemin={0} aria-valuemax={tracked.length} aria-valuenow={ticked}>
              <i style={{ transform: `scaleX(${ticked / tracked.length})` }} />
            </div>
          </div>
          <button className="btn btn--primary" onClick={startReviewing}>{ticked ? "Continue reviewing" : "Start reviewing"} <ArrowRight size={16} aria-hidden /></button>
        </div>
      )}
      {!loadedAll ? <div style={{ display: "grid", gap: 1 }}>{[0, 1, 2].map((i) => <Skeleton key={i} h={56} />)}</div> : items.length === 0 ? (
        <ul className="queue"><li className="queue__item"><CheckmarkFilled size={20} className="queue__sev--green" aria-hidden /><div>Nothing left to check. Every flagged item is resolved or ticked off.</div><span /><span /></li></ul>
      ) : (
        <ul className="queue">
          {items.map((it, i) => {
            const Icon = Sev[it.sev];
            const body = (
              <>
                <Icon size={20} className={`queue__sev--${it.sev}`} aria-hidden />
                <div><div>{it.text}</div>{it.sub && <div className="queue__sub">{it.sub}</div>}</div>
                <span className="queue__count">{it.count}</span>
                <span className="queue__go">{it.href?.startsWith("#") ? "Jump" : "Review"} <ArrowRight size={16} aria-hidden /></span>
              </>
            );
            return <li key={it.key} style={{ "--i": i } as React.CSSProperties}>
              {it.href?.startsWith("#") ? <a className="queue__item" href={it.href} style={{ "--i": i } as React.CSSProperties}>{body}</a>
                : it.href ? <Link className="queue__item" href={it.href} style={{ "--i": i } as React.CSSProperties}>{body}</Link>
                  : <button className="queue__item" style={{ "--i": i, width: "100%", background: "none", border: 0, textAlign: "left", cursor: "pointer", font: "inherit" } as React.CSSProperties} onClick={it.onClick}>{body}</button>}
            </li>;
          })}
        </ul>
      )}
    </section>
  );

  const extraction = (
    <section className="section" key="steps">
      <div className="section__head">
        <h2 className="section__title">Extraction</h2>
        <span className="section__aside">Each step replaces only its own results.</span>
      </div>
      <ul className="stepstrip">{steps.map((st) => <StepRow key={st.key} step={st} />)}</ul>
    </section>
  );

  const docsByFile = (p?.files ?? []).map((f) => ({ file: f, docs: (documents.data ?? []).filter((d) => d.file_id === f.id) }));
  const docs = (
    <section className="section" key="docs" id="documents">
      <div className="section__head"><h2 className="section__title">Documents</h2><span className="section__aside">What each submitted file contains.</span></div>
      {!documents.data && <Skeleton h={120} />}
      {documents.data && documents.data.length === 0 && <Empty title="No documents analysed yet">Run the documents step above to find the drawing sets and reports inside each file.</Empty>}
      {documents.data && documents.data.length > 0 && docsByFile.filter((g) => g.docs.length).map(({ file, docs: list }) => (
        <div className="filegroup" key={file.id}>
          <div className="filegroup__head">
            <span className="filegroup__name">{file.name}</span>
            <span className="muted">{file.pages ?? "?"} pages · {fmtBytes(file.size)}</span>
            <div className="spacer" />
            <StatusTag status={file.status} />
          </div>
          <table className="dt dt--compact" onKeyDown={rowKeys}>
            <thead><tr><th className="shrink">Kind</th><th>Title</th><th>Firm</th><th className="shrink">Date</th><th className="shrink">Number</th><th className="shrink">Pages</th></tr></thead>
            <tbody>
              {list.map((d, i) => (
                <tr key={d.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties}
                  onClick={() => { const pid = pageIdAt(d.file_name, d.first_page); if (pid) viewer.open(pid); }}>
                  <td><Tag tone={d.kind === "report" ? "blue" : "gray"}>{kindLabel(d.kind)}</Tag></td>
                  <td>
                    {d.title ?? <span className="muted">Untitled</span>}
                    {d.flags.length > 0 && <div className="rowflags" style={{ marginTop: 4 }}>{d.flags.map((f, k) => <Tag key={k} tone="yellow" icon={WarningAltFilled}>{f}</Tag>)}</div>}
                    {d.parts.length > 1 && <ul className="parts">{d.parts.map((pt, k) => <li key={k}>{kindLabel(pt.kind)} {pageRange(pt.first_page, pt.last_page)}</li>)}</ul>}
                  </td>
                  <td>{d.firm ?? <span className="muted">–</span>}</td>
                  <td className="shrink">{d.date ? fmtDate(d.date) : <span className="muted">–</span>}</td>
                  <td className="shrink">{d.number ? <Mono>{d.number}</Mono> : <span className="muted">–</span>}</td>
                  <td className="shrink">{pageRange(d.first_page, d.last_page)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );

  const files = (
    <section className="section" key="files" id="files">
      <div className="section__head"><h2 className="section__title">Files and intake</h2></div>
      <FilesPanel />
    </section>
  );

  return (
    <div className="page" style={{ maxWidth: 1120 }}>
      <PageHead title={p?.name ?? <Skeleton w={320} h={36} />} docTitle={p?.name ? `${p.name} overview` : undefined} sub={p ? subline : <Skeleton w={420} h={16} />} />
      {p && p.scope && <p className="muted" style={{ maxWidth: "72ch", marginTop: -16, marginBottom: 32 }}>{p.scope}</p>}
      {anyDone ? <>{queue}{extraction}{docs}{files}</> : <>{files}{extraction}</>}
      {project.error && !p && <p className="muted">Could not load this project: {project.error}</p>}
    </div>
  );
}
