"use client";

// The documents step of the application form (T3.4): one row per document slot, files go straight to storage with a signed URL (progress
// shown), then the server checks them. Carbon's file uploader: a button (or drop), then each file with its state in words and a shape.

import { CheckmarkFilled, Close, Document, ErrorFilled, InProgress, WarningAltFilled } from "@carbon/icons-react";
import { useRef, useState, type DragEvent } from "react";
import { api, type ProjectSlot, type SubmittedFile } from "@/lib/api";
import { fmtBytes } from "@/lib/format";
import { t } from "@/lib/i18n";
import { Tag } from "./ui";

type Sending = { key: string; slot: string; name: string; size: number; progress: number; error?: string };

/** PUT the file to the signed URL, reporting progress (fetch cannot report upload progress). */
function put(url: string, headers: Record<string, string>, file: File, onProgress: (p: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    Object.entries(headers).forEach(([k, v]) => xhr.setRequestHeader(k, v));
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    xhr.onload = () => (xhr.status >= 200 && xhr.status < 300 ? resolve() : reject(new Error(t("upload.refused", { status: xhr.status }))));
    xhr.onerror = () => reject(new Error(t("upload.dropped")));
    xhr.send(file);
  });
}

const STATE: Record<SubmittedFile["status"], { word: () => string; Icon: typeof CheckmarkFilled; tone: string }> = {
  uploading: { word: () => t("upload.state.uploading"), Icon: InProgress, tone: "gray" },
  checking: { word: () => t("upload.state.checking"), Icon: InProgress, tone: "blue" },
  ok: { word: () => t("upload.state.ok"), Icon: CheckmarkFilled, tone: "green" },
  warnings: { word: () => t("upload.state.warnings"), Icon: WarningAltFilled, tone: "yellow" },
  blocked: { word: () => t("upload.state.blocked"), Icon: ErrorFilled, tone: "red" },
};

export default function SlotUploads({ slug, projectId, slots, files, onChange, disabled }: {
  slug: string; projectId: string; slots: ProjectSlot[]; files: SubmittedFile[]; onChange: () => void; disabled?: boolean;
}) {
  const [sending, setSending] = useState<Sending[]>([]);
  const [problem, setProblem] = useState<Record<string, string>>({});
  const [over, setOver] = useState<string | null>(null);
  const inputs = useRef<Record<string, HTMLInputElement | null>>({});

  async function send(slot: ProjectSlot, list: File[]) {
    setProblem((p) => ({ ...p, [slot.key]: "" }));
    const chosen = slot.multiple ? list : list.slice(0, 1);
    const notPdf = chosen.filter((f) => !/\.pdf$/i.test(f.name));
    if (notPdf.length) {
      setProblem((p) => ({ ...p, [slot.key]: t("upload.not_pdf", { names: notPdf.map((f) => f.name).join(", ") }) }));
      return;
    }
    if (!slot.multiple) {          // replace: the earlier file goes first (a slot that takes one file refuses a second)
      for (const old of files.filter((f) => f.slot === slot.key)) await api.removeFile(slug, old.id).catch(() => undefined);
    }
    await Promise.all(chosen.map(async (file) => {
      const key = `${slot.key}:${file.name}:${file.size}:${Date.now()}`;
      setSending((s) => [...s, { key, slot: slot.key, name: file.name, size: file.size, progress: 0 }]);
      const progress = (p: number) => setSending((s) => s.map((x) => (x.key === key ? { ...x, progress: p } : x)));
      try {
        const ticket = await api.startUpload(slug, projectId, { slot: slot.key, name: file.name, size: file.size });
        try {
          await put(ticket.url, ticket.headers, file, progress);
          await api.completeUpload(slug, ticket.file.id);
        } catch (e) {
          await api.removeFile(slug, ticket.file.id).catch(() => undefined);
          throw e;
        }
        setSending((s) => s.filter((x) => x.key !== key));
      } catch (e) {
        setSending((s) => s.map((x) => (x.key === key ? { ...x, error: (e as Error).message } : x)));
      }
    }));
    onChange();
  }

  async function remove(file: SubmittedFile) {
    try { await api.removeFile(slug, file.id); } catch (e) { setProblem((p) => ({ ...p, [file.slot]: (e as Error).message })); }
    onChange();
  }

  function drop(slot: ProjectSlot, e: DragEvent) {
    e.preventDefault();
    setOver(null);
    if (!disabled) send(slot, [...e.dataTransfer.files]);
  }

  return (
    <ul className="uploads">
      {slots.map((slot) => {
        const mine = files.filter((f) => f.slot === slot.key);
        const busy = sending.filter((s) => s.slot === slot.key);
        const has = mine.some((f) => f.status !== "blocked");
        const inputId = `up-${slot.key}`;
        return (
          <li key={slot.key} className={`uploads__slot${over === slot.key ? " is-over" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setOver(slot.key); }} onDragLeave={() => setOver(null)} onDrop={(e) => drop(slot, e)}>
            <div className="uploads__head">
              <div className="uploads__text">
                <span className="uploads__label" id={`${inputId}-label`}>{slot.label}</span>
                {slot.reason && <span className="needs__why">{slot.reason}</span>}
                {slot.help && <span className="helper">{slot.help}</span>}
              </div>
              <Tag tone={slot.required ? "blue" : "gray"}>{slot.required ? t("upload.required") : t("upload.optional")}</Tag>
            </div>
            {(mine.length > 0 || busy.length > 0) && (
              <ul className="uploads__files" aria-label={t("upload.files_for", { label: slot.label })}>
                {mine.map((f) => {
                  const st = STATE[f.status];
                  const notes = f.checks.filter((c) => c.level !== "info");
                  return (
                    <li key={f.id} className={`upfile upfile--${st.tone}`}>
                      <div className="upfile__row">
                        <Document size={16} aria-hidden className="upfile__doc" />
                        <span className="upfile__name">{f.name}</span>
                        <span className="upfile__meta">{fmtBytes(f.size)}{f.pages ? ` · ${f.pages} ${f.pages === 1 ? t("upload.page") : t("upload.pages")}` : ""}</span>
                        <span className="upfile__state"><st.Icon size={16} aria-hidden className={f.status === "checking" ? "spin" : undefined} /> {st.word()}</span>
                        <button type="button" className="upfile__remove" onClick={() => remove(f)} disabled={disabled} aria-label={t("upload.remove", { name: f.name })}><Close size={16} aria-hidden /></button>
                      </div>
                      {notes.length > 0 && f.status !== "checking" && (
                        <ul className="upfile__notes">{notes.map((c, i) => <li key={i}>{c.message}</li>)}</ul>
                      )}
                    </li>
                  );
                })}
                {busy.map((s) => (
                  <li key={s.key} className={`upfile${s.error ? " upfile--red" : ""}`}>
                    <div className="upfile__row">
                      <Document size={16} aria-hidden className="upfile__doc" />
                      <span className="upfile__name">{s.name}</span>
                      <span className="upfile__meta">{fmtBytes(s.size)}</span>
                      <span className="upfile__state">
                        {s.error ? <><ErrorFilled size={16} aria-hidden /> {t("upload.failed")}</> : t("upload.progress", { n: Math.round(s.progress * 100) })}
                      </span>
                      {s.error && <button type="button" className="upfile__remove" aria-label={t("upload.dismiss", { name: s.name })} onClick={() => setSending((x) => x.filter((y) => y.key !== s.key))}><Close size={16} aria-hidden /></button>}
                    </div>
                    {s.error
                      ? <p className="upfile__notes" role="alert">{s.error}</p>
                      : <div className="upfile__bar" role="progressbar" aria-label={t("upload.uploading", { name: s.name })} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(s.progress * 100)}><span style={{ transform: `scaleX(${s.progress})` }} /></div>}
                  </li>
                ))}
              </ul>
            )}
            {problem[slot.key] && <p className="form-error" role="alert">{problem[slot.key]}</p>}
            <div className="uploads__add">
              <input ref={(el) => { inputs.current[slot.key] = el; }} id={inputId} type="file" accept="application/pdf,.pdf" multiple={slot.multiple} className="sr-only"
                aria-labelledby={`${inputId}-label ${inputId}-btn`} disabled={disabled || busy.some((b) => !b.error)}
                onChange={(e) => { const list = [...(e.target.files ?? [])]; e.target.value = ""; if (list.length) send(slot, list); }} />
              <button type="button" id={`${inputId}-btn`} className="btn btn--tertiary btn--sm" disabled={disabled || busy.some((b) => !b.error)} onClick={() => inputs.current[slot.key]?.click()}>
                {!slot.multiple && has ? t("upload.replace") : slot.multiple && mine.length ? t("upload.add_more") : slot.multiple ? t("upload.add_files") : t("upload.add_file")}
              </button>
              <span className="helper uploads__hint">{slot.multiple ? t("upload.hint.files") : t("upload.hint.file")}</span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
