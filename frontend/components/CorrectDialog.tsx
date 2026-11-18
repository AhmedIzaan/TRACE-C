"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { api } from "@/lib/api";
import { Notice } from "./ui";

export type CorrectField = { field: string; label: string; value: string; number?: boolean };

/** Correct a value the system misread (T6.6): one reason, one or more fields. Each changed field is a correction of its own; the checks that read it run again. */
export default function CorrectDialog({ projectId, target, rowId, title, fields, onClose, onDone }: {
  projectId: string; target: "sheets" | "facts"; rowId: string; title: string; fields: CorrectField[]; onClose: () => void; onDone: (rechecked: Record<string, number | string>) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>(Object.fromEntries(fields.map((f) => [f.field, f.value])));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const changed = fields.filter((f) => values[f.field].trim() !== f.value.trim());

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
