"use client";

import { CheckmarkFilled, ErrorFilled, Renew } from "@carbon/icons-react";
import Link from "next/link";
import { useState } from "react";
import { Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useProjectData } from "@/lib/data";
import { useApi } from "@/lib/useApi";

/** What a failed run left behind (T4.1, E7): which steps finished and what they found, which one stopped and why, and a button that carries on with exactly the steps that did not finish. Shown
 * on every page of the project while a step is in the failed state; a person who may run extraction sees the button. The applicant is never offered it (a retry spends model calls). */
export default function ProcessingNotice() {
  const { id, project, steps, refresh } = useProjectData();
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const may = !!access.data?.actions.includes("extract.run");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const failed = steps.find((s) => s.status === "failed");
  const running = steps.some((s) => s.status === "queued" || s.status === "running");
  if (!failed || running) return null;
  const finished = steps.filter((s) => s.status === "done");
  const stuck = project.data?.state === "processing" || project.data?.state === "submitted";

  async function retry() {
    setBusy(true);
    setError("");
    try {
      await api.retryProcessing(id);
      refresh();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <Notice tone="red" title={`Processing stopped at “${failed.label}”`}
      action={may ? <button type="button" className="btn btn--tertiary btn--sm" onClick={retry} disabled={busy}>{busy ? "Starting…" : "Retry from here"} <Renew size={16} aria-hidden /></button> : undefined}>
      <p>{failed.error || "The worker reported an error."}</p>
      <p className="helper" style={{ marginTop: 8 }}>
        {finished.length} of {steps.length} steps finished and their results are kept. {stuck ? "The application waits at processing until the rest has run." : ""}
        {may ? " Retry runs only the steps that did not finish." : " A reviewer with the right to run extraction can retry it."}
      </p>
      <ul className="stepsummary" style={{ listStyle: "none", margin: "8px 0 0", padding: 0, display: "grid", gap: 4 }}>
        {steps.map((s) => (
          <li key={s.key} style={{ display: "flex", gap: 8, alignItems: "center" }}>
            {s.status === "done" ? <CheckmarkFilled size={16} aria-hidden /> : s.status === "failed" ? <ErrorFilled size={16} aria-hidden /> : <span aria-hidden style={{ width: 16 }} />}
            <span>{s.label}</span>
            <span className="helper">{s.status === "done" ? "finished" : s.status === "failed" ? "stopped" : "not run"}</span>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="form-error" style={{ marginTop: 8 }}>{error}</p>}
      <p className="helper" style={{ marginTop: 8 }}><Link href={`/projects/${id}/setup`}>See each step on the Setup page</Link></p>
    </Notice>
  );
}
