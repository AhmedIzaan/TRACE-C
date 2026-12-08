"use client";

import { Play, Renew, WarningAltFilled } from "@/components/icons";
import { useState } from "react";
import FilesPanel from "@/components/FilesPanel";
import CodeEditionsPanel from "@/components/CodeEditionsPanel";
import WorkflowPanel from "@/components/WorkflowPanel";
import { Empty, Mono, Notice, PageHead, Skeleton, StatusTag, Tag } from "@/components/ui";
import { api, StepKey } from "@/lib/api";
import { StepState, useProjectData } from "@/lib/data";
import { fmtBytes, fmtDate, fmtDateTime, kindLabel, pageRange } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useMay } from "@/lib/may";
import { useApi } from "@/lib/useApi";
import { useViewer } from "@/lib/viewer";

const STEP_NOTE: Record<StepKey, string> = {
  pages: "Reads every page again. OCR on scanned sets can take several minutes.",
  documents: "Re-finds the documents in each file. Quick, and replaces the document list.",
  sheets: "Re-reads sheet numbers and titles. This may use vision-model calls.",
  reports: "Rebuilds every report outline and citation list. Quick.",
  facts: "Re-reads the design values on the drawings and in the reports. This may use vision-model calls.",
  agents: "Runs the checks again on the stored data and replaces their findings. Quick; it uses no model.",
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

export default function SetupPage() {
  const data = useProjectData();
  const { id, project, documents, steps, pageIdAt } = data;
  const viewer = useViewer();
  const p = project.data;
  const anyDone = steps.some((s) => s.status === "done");
  const advanced = useMay()("task.assign");      // leads and admins: the steps one by one

  const budget = useApi(`project-budget:${id}:${steps.map((s) => s.status).join("")}`, () => api.projectBudget(id));
  const b = budget.data;
  const extraction = (
    <section className="section" key="steps" style={anyDone ? undefined : { marginTop: 0 }}>
      <div className="section__head">
        <h2 className="section__title">Extraction</h2>
        <span className="section__aside">A re-run replaces only that step&apos;s results.</span>
      </div>
      {b && (b.budget.reached || b.budget.warn) && (
        <Notice tone={b.budget.reached ? "red" : "yellow"} title={b.budget.reached ? "The county's AI budget for this month is used." : "The county has used most of its AI budget for this month."}>
          {b.budget.used.toLocaleString()} of {b.budget.limit.toLocaleString()} model calls. {b.budget.reached ? "Steps that read pages with the model will not start until the budget is raised; the others still run." : `A full run of this application would use up to about ${b.calls.toLocaleString()} calls.`}
        </Notice>
      )}
      <ul className="stepstrip">{steps.map((st) => <StepRow key={st.key} step={st} />)}</ul>
    </section>
  );

  const docsByFile = (p?.files ?? []).map((f) => ({ file: f, docs: (documents.data ?? []).filter((d) => d.file_id === f.id) }));
  const docs = (
    <section className="section" key="docs" id="documents">
      <div className="section__head"><h2 className="section__title">Documents</h2><span className="section__aside">What each submitted file contains.</span></div>
      {!documents.data && <Skeleton h={120} />}
      {documents.data && documents.data.length === 0 && <Empty title="No documents analysed yet">They appear here once the files have been processed.</Empty>}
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
      <div className="section__head"><h2 className="section__title">Submitted files</h2>{p && p.state !== "draft" && <a className="btn btn--ghost btn--sm" href={api.exportZipUrl(p.id)} download>Download everything (ZIP)</a>}</div>
      <FilesPanel startable={!anyDone} />
    </section>
  );

  const subline = p && [
    p.address, p.parcel && `APN ${p.parcel}`, p.jurisdiction,
    p.submission_type === "resubmittal" ? `Resubmittal, cycle ${p.cycle}` : "Initial submission",
    p.permit_numbers?.length ? `Permit ${p.permit_numbers.join(", ")}` : null,
  ].filter(Boolean).join(" · ");

  return (
    <div className="page" style={{ maxWidth: 1056 }}>
      <PageHead title="Files" docTitle={p?.name ? `${p.name} files` : undefined} sub={p ? subline : <Skeleton w={420} h={16} />} />
      {p && p.scope && <p className="muted" style={{ maxWidth: "72ch", marginTop: -16, marginBottom: 32 }}>{p.scope}</p>}
      {files}{advanced && extraction}{p && p.state !== "draft" && <CodeEditionsPanel projectId={p.id} locked={["approved", "withdrawn", "expired"].includes(p.state ?? "")} />}{p && p.state !== "draft" && <WorkflowPanel projectId={p.id} state={p.state} />}{anyDone && docs}
      {project.error && !p && <p className="muted">Could not load this project: {project.error}</p>}
    </div>
  );
}
