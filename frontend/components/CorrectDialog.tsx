"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { api } from "@/lib/api";
import { Notice } from "./ui";

export type CorrectField = { field: string; label: string; value: string; number?: boolean };
/** What is already corrected on the row (the row's `corrected` map): shown with a Withdraw button each. */
export type InForce = Record<string, { old: unknown; new: unknown; by?: string; at?: string; id?: string; reason?: string | null }> | undefined;

/** Correct a value the system misread (T6.6): one reason, one or more fields. Each changed field is a correction of its own; the checks that read it run again. */
export default function CorrectDialog({ projectId, target, rowId, title, fields, inForce, onClose, onDone }: {
  projectId: string; target: "sheets" | "facts"; rowId: string; title: string; fields: CorrectField[]; inForce?: InForce; onClose: () => void; onDone: (rechecked: Record<string, number | string>) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>(Object.fromEntries(fields.map((f) => [f.field, f.value])));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const changed = fields.filter((f) => values[f.field].trim() !== f.value.trim());
  const corrections = fields.flatMap((f) => (inForce?.[f.field]?.id ? [{ ...inForce[f.field]!, field: f.field, label: f.label }] : []));
  const [asking, setAsking] = useState("");
  const shown = (v: unknown) => (v === null || v === undefined || v === "" ? "nothing" : String(v));

  async function withdraw(id: string) {
    setBusy(true); setError("");
    try {
      const answer = await api.withdrawCorrection(id);
      onDone(answer.rechecked ?? {});
    } catch (e) { setError((e as Error).message); setBusy(false); setAsking(""); }
  }

  async function save() {
    setBusy(true); setError("");
    const all: Record<string, number | string> = {};
    try {
      for (const f of changed) {
        const raw = values[f.field].trim();
        const answer = await api.addCorrection(projectId, { target, row_id: rowId, field: f.field, new_value: f.number ? Number(raw) : raw, reason: reason.trim() || undefined });
        Object.assign(all, answer.rechecked ?? {});
      }
      onDone(all);
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }

  return (
    <Modal title={title} onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>Cancel</button><button className="btn btn--primary" disabled={busy || changed.length === 0} onClick={save}>Save correction</button></>}>
      {corrections.length > 0 && (
        <section aria-labelledby="in-force" style={{ marginBottom: 20 }}>
          <h3 id="in-force" className="review__title">Corrected so far</h3>
          <ul className="applist">
            {corrections.map((c) => (
              <li key={c.id} className="applist__item" style={{ alignItems: "flex-start" }}>
                <div className="applist__text">
                  <span className="applist__name">{c.label}: read as <strong>{shown(c.old)}</strong>, corrected to <strong>{shown(c.new)}</strong></span>
                  <span className="applist__meta">{[c.by, c.at ? new Date(c.at).toLocaleString() : null, c.reason ? `“${c.reason}”` : null].filter(Boolean).join(" · ")}</span>
                  {asking === c.id && <span className="helper" role="status">Go back to the reading before this correction? The checks that use it run again.</span>}
                </div>
                {asking === c.id
                  ? <div className="form-actions"><button type="button" className="btn btn--danger btn--sm" disabled={busy} onClick={() => withdraw(c.id!)}>Yes, withdraw it</button><button type="button" className="btn btn--ghost btn--sm" disabled={busy} onClick={() => setAsking("")}>Keep it</button></div>
                  : <button type="button" className="btn btn--tertiary btn--sm" disabled={busy} onClick={() => setAsking(c.id!)}>Withdraw<span className="sr-only"> the correction of {c.label}</span></button>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {fields.map((f) => (
        <label key={f.field} className="field" style={{ marginBottom: 12 }}>
          <span className="field__label">{f.label}</span>
          <input className="input" inputMode={f.number ? "decimal" : undefined} value={values[f.field]} onChange={(e) => setValues((v) => ({ ...v, [f.field]: e.target.value }))} />
        </label>
      ))}
      <label className="field"><span className="field__label">Why (optional)</span><input className="input" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <p className="helper">The reading is kept as it was; the checks use your correction, and run again now.</p>
      {error && <Notice tone="red" title="Not saved">{error}</Notice>}
    </Modal>
  );
}
