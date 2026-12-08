"use client";

import { ArrowRight } from "@/components/icons";
import { useState } from "react";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useProjectData } from "@/lib/data";
import { invalidate, useApi } from "@/lib/useApi";

/** The decision at intake (T4.2, D9): accept the submission into review, or send it back with a message the applicant reads as written. A person
 *  decides; the checks only inform. Shown on the Overview while an application waits at intake, and under the checks on the Intake page. */
export default function IntakeDecision() {
  const { id, project } = useProjectData();
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const can = !!access.data?.actions.includes("intake.decide");
  const [returning, setReturning] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function decide(run: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await run();
      invalidate(`p:${id}:`);
      await project.reload();
      setReturning(false);
      setMessage("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="intake__decide-body">
      {!can && !access.loading && <p className="helper">Only county staff who review applications can decide at intake.</p>}
      {error && <Notice tone="red" title="That did not go through">{error}</Notice>}
      {can && !returning && (
        <div className="form-actions">
          <button className="btn btn--primary" disabled={busy} onClick={() => decide(() => api.acceptIntake(id))}>Accept into review <ArrowRight size={16} aria-hidden /></button>
          <button className="btn btn--tertiary" disabled={busy} onClick={() => setReturning(true)}>Return to applicant</button>
        </div>
      )}
      {can && returning && (
        <div className="intake__return">
          <label className="field">
            <span className="field__label">What should the applicant fix? They will read this exactly as written.</span>
            <textarea className="textarea" rows={5} maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)} autoFocus />
            <span className="helper">{message.length} of 1000 characters</span>
          </label>
          <div className="form-actions">
            <button className="btn btn--primary" disabled={busy || !message.trim()} onClick={() => decide(() => api.returnIntake(id, message.trim()))}>Return to applicant</button>
            <button className="btn btn--ghost" disabled={busy} onClick={() => { setReturning(false); setError(""); }}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}
