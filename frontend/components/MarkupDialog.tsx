"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { api, type Box } from "@/lib/api";
import { Notice } from "./ui";

/** A comment about a spot the reviewer marked on a sheet (T6.4, I3): a comment for the applicant, or an internal note. The box is kept with it, so it shows on the sheet and in the corrections report. */
export default function MarkupDialog({ projectId, pageId, box, onClose, onDone }: { projectId: string; pageId: string; box: Box; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState("");
  const [kind, setKind] = useState<"comment" | "note">("comment");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setBusy(true); setError("");
    try { await api.addComment(projectId, { kind, body: text.trim(), markup: { page_id: pageId, box } }); onDone(); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <Modal title="Comment on this spot" onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>Cancel</button><button className="btn btn--primary" disabled={busy || !text.trim()} onClick={save}>{kind === "note" ? "Add note" : "Add comment"}</button></>}>
      <label className="field"><span className="field__label">What should the applicant fix or answer here?</span><textarea className="textarea" rows={4} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} autoFocus /></label>
      <label className="field" style={{ marginTop: 12 }}><span className="field__label">Kind</span>
        <select className="select" value={kind} onChange={(e) => setKind(e.target.value as "comment" | "note")}><option value="comment">Comment to the applicant</option><option value="note">Internal note</option></select></label>
      {error && <Notice tone="red" title="Not saved">{error}</Notice>}
    </Modal>
  );
}
