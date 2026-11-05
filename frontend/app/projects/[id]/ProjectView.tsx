"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Check, Job, PagesSummary, ProjectDetail, SubmittedFile } from "@/lib/api";
import Search from "./Search";

const SLOT_HELP: Record<string, string> = {
  drawings: "The full drawing set as one PDF (or one per discipline). Full-size sheets, bookmarked by sheet.",
  geotech_report: "Each geotechnical report and each addendum as its own PDF.",
  structural_calcs: "Structural calculations, signed and stamped.",
  correction_response: "Your written response to each correction comment (resubmittals).",
  other: "Anything else the reviewer should see.",
};

const STATUS_TEXT: Record<string, string> = {
  checking: "Checking uploaded files…",
  blocked: "Some items block this submission. Fix them before processing.",
  warnings: "Ready, with warnings. Review them and accept to continue.",
  ok: "All intake checks passed.",
};

function Checks({ checks }: { checks: Check[] }) {
  if (!checks.length) return null;
  const order = { blocked: 0, warning: 1, info: 2 };
  return (
    <ul className="checks">
      {[...checks].sort((a, b) => order[a.level] - order[b.level]).map((c, n) => (
        <li key={n} className={c.level}><b>{c.level === "info" ? "Note" : c.level === "warning" ? "Warning" : "Blocked"}:</b> {c.message}</li>
      ))}
    </ul>
  );
}

function FileRow({ file, onDelete }: { file: SubmittedFile; onDelete: () => void }) {
  const disciplines = file.info.disciplines ? Object.entries(file.info.disciplines).map(([d, n]) => `${d} ${n}`).join(", ") : "";
  return (
    <div className="file">
      <div className="row">
        <span className={`badge ${file.status}`}>{file.status}</span>
        <b>{file.name}</b>
        <span className="muted">{file.pages ?? "?"} pages · {(file.size / 1e6).toFixed(1)} MB{file.note ? ` · ${file.note}` : ""}</span>
        <div className="spacer" />
        <button className="ghost small" onClick={onDelete}>Remove</button>
      </div>
      {disciplines && <div className="muted" style={{ fontSize: 13, marginTop: 4 }}>Sheets by discipline: {disciplines}</div>}
      <Checks checks={file.checks} />
    </div>
  );
}

function Slot({ slot, label, files, onUpload, onDelete }: {
  slot: string; label: string; files: SubmittedFile[]; onUpload: (files: File[], slot: string) => void; onDelete: (id: string) => void;
}) {
  const [over, setOver] = useState(false);
  const input = `file-${slot}`;
  return (
    <div className="panel">
      <div className="row"><h3 style={{ margin: 0, fontSize: 16 }}>{label}</h3><span className="muted" style={{ fontSize: 13 }}>{SLOT_HELP[slot]}</span></div>
      {files.map((f) => <FileRow key={f.id} file={f} onDelete={() => onDelete(f.id)} />)}
      <label
        htmlFor={input}
        className={`drop${over ? " over" : ""}`}
        style={{ display: "block", marginTop: 10 }}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); onUpload(Array.from(e.dataTransfer.files), slot); }}
      >
        Drop PDF files here or click to choose
      </label>
      <input id={input} type="file" accept="application/pdf,.pdf" multiple hidden
        onChange={(e) => { onUpload(Array.from(e.target.files ?? []), slot); e.target.value = ""; }} />
    </div>
  );
}

function JobRow({ job }: { job: Job }) {
  return (
    <div className="file">
      <div className="row">
        <span className={`badge ${job.status}`}>{job.status}</span>
        <b>Extraction</b>
        <span className="muted">{job.step ?? (job.status === "done" ? "Finished" : "")}</span>
      </div>
      {(job.status === "running" || job.status === "queued") && (
        <div className="bar" style={{ marginTop: 8 }}><div style={{ width: `${Math.round(job.progress * 100)}%` }} /></div>
      )}
      {job.error && <div className="error">{job.error}</div>}
      {job.summary.pages && <PagesSummaryView s={job.summary.pages} />}
    </div>
  );
}

function PagesSummaryView({ s }: { s: PagesSummary }) {
  const items: [string, string | number][] = [
    ["Pages read", s.pages], ["Text blocks", s.blocks.toLocaleString()],
    ["Pages read by OCR", s.ocr_full], ["Pages with unreadable text areas", s.pages_with_unread ?? 0],
    ["OCR words kept", s.ocr_words.toLocaleString()], ["Low-confidence OCR lines dropped", s.ocr_dropped_lines],
    ["Pages with notes", s.pages_with_notes], ["Time", s.seconds != null ? `${s.seconds} s` : "…"],
  ];
  return (
    <>
      <dl className="summary">{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {!s.ocr_available && <p className="error">OCR is not installed on the worker; pages without text were not read.</p>}
    </>
  );
}

export default function ProjectView({ id }: { id: string }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [slots, setSlots] = useState<Record<string, string>>({});
  const [uploading, setUploading] = useState<string[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => api.project(id).then(setProject).catch((e) => setError(e.message)), [id]);

  useEffect(() => { load(); api.slots().then(setSlots); }, [load]);

  const busy = !!project && (project.intake.status === "checking" ||
    project.jobs.some((j) => j.status === "queued" || j.status === "running"));
  useEffect(() => {
    if (!busy) return;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [busy, load]);

  async function upload(files: File[], slot: string) {
    setError("");
    for (const file of files) {
      setUploading((u) => [...u, file.name]);
      try { await api.upload(id, slot, file); } catch (e) { setError(`${file.name}: ${(e as Error).message}`); }
      setUploading((u) => u.filter((n) => n !== file.name));
      await load();
    }
  }

  async function act(fn: () => Promise<unknown>) {
    setError("");
    try { await fn(); } catch (e) { setError((e as Error).message); }
    await load();
  }

  if (!project) return <p className="muted">{error || "Loading…"}</p>;
  const { intake } = project;
  const extractions = project.jobs.filter((j) => j.kind === "extraction").reverse();
  const running = extractions.some((j) => j.status === "queued" || j.status === "running");

  return (
    <>
      <h1>{project.name}</h1>
      <div className="muted">
        {project.jurisdiction}{project.address ? ` · ${project.address}` : ""}{project.parcel ? ` · APN ${project.parcel}` : ""}
        {" · "}{project.submission_type === "resubmittal" ? `Resubmittal, cycle ${project.cycle}` : "Initial submission"}
        {project.permit_numbers?.length ? ` · Permit ${project.permit_numbers.join(", ")}` : ""}
      </div>

      <h2>Intake</h2>
      <div className={`banner ${intake.status}`}>
        <div className="row">
          <span className={`badge ${intake.status}`}>{intake.status}</span>
          <span>{STATUS_TEXT[intake.status]}</span>
          <div className="spacer" />
          {intake.status === "warnings" && (
            <label><input type="checkbox" style={{ width: "auto" }} checked={project.warnings_accepted}
              onChange={(e) => act(() => api.updateProject(id, { warnings_accepted: e.target.checked }))} /> Accept warnings</label>
          )}
          <button disabled={!intake.can_extract || running} onClick={() => act(() => api.extract(id))}>Start processing</button>
        </div>
        <Checks checks={intake.project_checks} />
      </div>
      {uploading.length > 0 && <p className="muted">Uploading {uploading.join(", ")}…</p>}
      {error && <p className="error">{error}</p>}

      {extractions.length > 0 && (
        <>
          <h2>Processing</h2>
          <div className="panel">{extractions.map((j) => <JobRow key={j.id} job={j} />)}</div>
        </>
      )}

      {extractions.some((j) => j.status === "done") && (
        <>
          <h2>Search</h2>
          <Search projectId={id} />
        </>
      )}

      <h2>Documents</h2>
      {Object.entries(slots).map(([slot, label]) => (
        <Slot key={slot} slot={slot} label={label} files={project.files.filter((f) => f.slot === slot)}
          onUpload={upload} onDelete={(fileId) => act(() => api.deleteFile(fileId))} />
      ))}
    </>
  );
}
