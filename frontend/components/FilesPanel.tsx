"use client";

import { ErrorFilled, InformationFilled, Play, TrashCan, Upload, WarningAltFilled } from "@carbon/icons-react";
import { useEffect, useState } from "react";
import { api, Check, SubmittedFile } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { fmtBytes, plural } from "@/lib/format";
import { Checkbox, Notice, StatusTag } from "./ui";

const SLOT_HELP: Record<string, string> = {
  drawings: "The full drawing set as one PDF, or one per discipline. Full-size sheets, bookmarked by sheet.",
  geotech_report: "Each geotechnical report and each addendum as its own PDF.",
  structural_calcs: "Structural calculations, signed and stamped.",
  correction_response: "The written response to each correction comment (resubmittals).",
  other: "Anything else the reviewer should see.",
};

function Checks({ checks }: { checks: Check[] }) {
  if (!checks.length) return null;
  const order = { blocked: 0, warning: 1, info: 2 };
  const Icon = { blocked: ErrorFilled, warning: WarningAltFilled, info: InformationFilled };
  return (
    <ul className="checklist">
      {[...checks].sort((a, b) => order[a.level] - order[b.level]).map((c, n) => {
        const I = Icon[c.level];
        return <li key={n} className={c.level}><I size={16} aria-hidden /><span><b>{c.level === "info" ? "Note" : c.level === "warning" ? "Warning" : "Blocked"}.</b> {c.message}</span></li>;
      })}
    </ul>
  );
}

function FileRow({ file, onDelete }: { file: SubmittedFile; onDelete: () => void }) {
  const disciplines = file.info.disciplines ? Object.entries(file.info.disciplines).map(([d, n]) => `${d} ${n}`).join(", ") : "";
  return (
    <div className="slot__file">
      <div className="slot__row">
        <StatusTag status={file.status} />
        <b style={{ overflowWrap: "anywhere" }}>{file.name}</b>
        <span className="muted">{file.pages ?? "?"} pages · {fmtBytes(file.size)}{file.note ? ` · ${file.note}` : ""}</span>
        <div className="spacer" />
        <button className="btn btn--ghost btn--sm" onClick={onDelete}>Remove <TrashCan size={16} aria-hidden /></button>
      </div>
      {disciplines && <div className="helper">Sheets by discipline: {disciplines}</div>}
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
    <div className="slot">
      <div className="slot__head">
        <span className="slot__title">{label}</span>
        <span className="helper">{SLOT_HELP[slot]}</span>
      </div>
      {files.map((f) => <FileRow key={f.id} file={f} onDelete={() => onDelete(f.id)} />)}
      <input id={input} className="sr-only" type="file" accept="application/pdf,.pdf" multiple
        onChange={(e) => { onUpload(Array.from(e.target.files ?? []), slot); e.target.value = ""; }} />
      <label htmlFor={input} className="drop" data-over={over}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); onUpload(Array.from(e.dataTransfer.files), slot); }}>
        <Upload size={20} aria-hidden />
        <span>Drop PDF files here or click to choose</span>
      </label>
    </div>
  );
}

const INTAKE_TEXT: Record<string, string> = {
  checking: "Checking the uploaded files.",
  blocked: "Some items block this submission. Fix them before processing.",
  warnings: "Ready, with warnings. Review them and accept to continue.",
  ok: "All intake checks passed.",
};

export default function FilesPanel() {
  const { id, project, refresh, busy } = useProjectData();
  const [slots, setSlots] = useState<Record<string, string>>({});
  const [uploading, setUploading] = useState<string[]>([]);
  const [error, setError] = useState("");
  useEffect(() => { api.slots().then(setSlots).catch(() => undefined); }, []);

  const p = project.data;
  if (!p) return null;
  const { intake } = p;

  async function upload(files: File[], slot: string) {
    setError("");
    for (const file of files) {
      setUploading((u) => [...u, file.name]);
      try { await api.upload(id, slot, file); } catch (e) { setError(`${file.name}: ${(e as Error).message}`); }
      setUploading((u) => u.filter((n) => n !== file.name));
      refresh();
    }
  }
  async function act(fn: () => Promise<unknown>) {
    setError("");
    try { await fn(); } catch (e) { setError((e as Error).message); }
    refresh();
  }

  const tone = { ok: "green", warnings: "yellow", blocked: "red", checking: "blue" }[intake.status] as "green" | "yellow" | "red" | "blue";
  return (
    <>
      <Notice tone={tone} title={`Intake: ${INTAKE_TEXT[intake.status]}`}
        action={
          <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap" }}>
            {intake.status === "warnings" && (
              <Checkbox label="Accept warnings" checked={p.warnings_accepted} onChange={() => act(() => api.updateProject(id, { warnings_accepted: !p.warnings_accepted }))} />
            )}
            <button className="btn btn--primary btn--sm" disabled={!intake.can_extract || busy} onClick={() => act(() => api.extract(id))}>
              Run all steps <Play size={16} aria-hidden />
            </button>
          </div>}>
        {intake.project_checks.length > 0 && <Checks checks={intake.project_checks} />}
      </Notice>
      {uploading.length > 0 && <p className="muted" style={{ marginBottom: 16 }}>Uploading {plural(uploading.length, "file")}: {uploading.join(", ")}…</p>}
      {error && <Notice tone="red" title="Something went wrong">{error}</Notice>}
      {Object.entries(slots).map(([slot, label]) => (
        <Slot key={slot} slot={slot} label={label} files={p.files.filter((f) => f.slot === slot)}
          onUpload={upload} onDelete={(fileId) => act(() => api.deleteFile(fileId))} />
      ))}
    </>
  );
}
