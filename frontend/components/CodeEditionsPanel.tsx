"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { invalidate, useApi } from "@/lib/useApi";
import { LoadError, Notice, Skeleton, Tag } from "./ui";

type Edition = { edition: string; source: "county" | "override"; on?: string; reason?: string };

/** The code editions this application is reviewed against (T8.1): fixed from the county's settings when it was submitted; a reviewer can set another edition with a reason. */
export default function CodeEditionsPanel({ projectId, locked }: { projectId: string; locked: boolean }) {
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const can = !!access.data?.actions.includes("application.code_edition") && !locked;
  const data = useApi(`p:${projectId}:editions`, () => api.codeEditions(projectId));
  const [edit, setEdit] = useState<string | null>(null);
  const [error, setError] = useState("");
  const rows = Object.entries((data.data?.editions ?? {}) as Record<string, Edition>);

  async function reset(code: string) {
    setError("");
    try { await api.resetCodeEdition(projectId, code); await data.reload(); invalidate(`p:${projectId}:findings`); } catch (e) { setError((e as Error).message); }
  }

  return (
    <section className="section" id="editions">
      <div className="section__head"><h2 className="section__title">Code editions</h2><span className="section__aside">What the checks read.</span></div>
      {data.error && !data.data && <LoadError what="the editions" message={data.error} onRetry={data.reload} />}
      {!data.data && !data.error && <Skeleton h={60} />}
      {data.data && rows.length === 0 && <p className="helper">The county has not adopted a code edition for this date, so the checks use none.</p>}
      {error && <Notice tone="red" title="That did not go through">{error}</Notice>}
      {rows.length > 0 && (
        <ul className="applist">
          {rows.map(([code, e]) => (
            <li key={code} className="applist__item">
              <div className="applist__text">
                <span className="applist__name">{code} {e.edition}</span>
                <span className="applist__meta">{e.source === "override" ? `Set by a reviewer: ${e.reason ?? ""}` : `Adopted by the county${e.on ? `, in force on ${e.on}` : ""}`}</span>
              </div>
              {e.source === "override" && <Tag tone="yellow">Override</Tag>}
              {can && <button className="btn btn--ghost btn--sm" onClick={() => setEdit(code)}>Change</button>}
              {can && e.source === "override" && <button className="btn btn--ghost btn--sm" onClick={() => reset(code)}>Use the county&apos;s</button>}
            </li>
          ))}
        </ul>
      )}
      {edit && <ChangeDialog projectId={projectId} code={edit} current={(data.data?.editions as Record<string, Edition>)[edit]?.edition} onClose={() => setEdit(null)} onDone={() => { setEdit(null); data.reload(); invalidate(`p:${projectId}:findings`); }} />}
    </section>
  );
}

function ChangeDialog({ projectId, code, current, onClose, onDone }: { projectId: string; code: string; current?: string; onClose: () => void; onDone: () => void }) {
  const [edition, setEdition] = useState(current ?? "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setBusy(true); setError("");
    try { await api.setCodeEdition(projectId, code, edition.trim(), reason.trim()); onDone(); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <Modal title={`Review against another ${code} edition`} onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>Cancel</button><button className="btn btn--primary" disabled={busy || !edition.trim() || reason.trim().length < 5} onClick={save}>Save</button></>}>
      <label className="field"><span className="field__label">Edition (for example 2018)</span><input className="input" value={edition} onChange={(e) => setEdition(e.target.value)} autoFocus /></label>
      <label className="field" style={{ marginTop: 12 }}><span className="field__label">Why</span><textarea className="textarea" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <p className="helper">Run the checks again afterwards for the new edition to take effect.</p>
      {error && <Notice tone="red" title="Not saved">{error}</Notice>}
    </Modal>
  );
}
