"use client";

import { CheckmarkFilled, CircleDash, ErrorFilled, InProgress, Renew, UserAvatar } from "@carbon/icons-react";
import { useEffect, useState } from "react";
import { api, type StepState, type WorkflowRun } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { fmtDateTime } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";
import { LoadError, Notice, Skeleton, Tag } from "./ui";

const WORD: Record<StepState, string> = { pending: "Waiting", queued: "Queued", running: "Running", waiting: "Your turn", done: "Done", failed: "Failed", skipped: "Skipped" };
const TONE: Record<StepState, "gray" | "blue" | "green" | "red" | "yellow"> = { pending: "gray", queued: "blue", running: "blue", waiting: "yellow", done: "green", failed: "red", skipped: "gray" };
const ICON = { done: CheckmarkFilled, failed: ErrorFilled, running: InProgress, queued: InProgress, waiting: UserAvatar, pending: CircleDash, skipped: CircleDash } as const;
const RUN_WORD = { running: "Running", done: "Finished", failed: "Stopped: a step failed", cancelled: "Cancelled" } as const;

/** The review workflow of one application (T5.1): each step with its state, the person's step to mark done, a failed step to retry, and run again. */
export default function WorkflowPanel({ projectId, state }: { projectId: string; state?: string }) {
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const can = !!access.data?.actions.includes("workflow.run");
  const run = useApi<WorkflowRun | null>(`p:${projectId}:workflow`, () => api.workflow(projectId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(false);
  const r = run.data;
  const going = r?.status === "running";

  // While a run is going the page checks every two seconds; findings it adds are picked up when it finishes.
  const { reload } = run;
  useEffect(() => {
    if (!going) return;
    const timer = setInterval(() => { reload(); }, 2000);
    return () => clearInterval(timer);
  }, [going, reload]);
  const [was, setWas] = useState(false);
  useEffect(() => {
    if (was && !going) invalidate(`p:${projectId}:`);
    setWas(going);
  }, [going]); // eslint-disable-line react-hooks/exhaustive-deps

  async function act(fn: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await fn(); await reload(); setConfirm(false); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return (
    <section className="section" id="workflow">
      <div className="section__head">
        <h2 className="section__title">Review workflow</h2>
        {r && <span className="section__aside">{r.name ?? r.template} · started {fmtDateTime(r.created_at)}</span>}
      </div>
      {run.error && !r && <LoadError what="the workflow" message={run.error} onRetry={run.reload} />}
      {run.loading && !r && !run.error && <Skeleton h={120} />}
      {run.data === null && <p className="helper">No workflow has run on this application. One starts when the submission is accepted into review.</p>}
      {error && <Notice tone="red" title="That did not go through">{error}</Notice>}
      {r && (
        <>
          <div className="intake__state">
            <Tag tone={r.status === "done" ? "green" : r.status === "failed" ? "red" : r.status === "cancelled" ? "gray" : "blue"}>{RUN_WORD[r.status]}</Tag>
          </div>
          <ul className="applist" aria-label="Workflow steps">
            {r.steps.map((s) => {
              const Icon = ICON[s.status];
              return (
                <li key={s.id} className="applist__item">
                  <div className="applist__text">
                    <span className="applist__name">{s.title}</span>
                    <span className="applist__meta">
                      {s.kind === "human" ? `A person${s.queue ? ` · ${s.queue} queue` : ""}` : "Automatic check"}
                      {s.status === "done" && s.kind === "agent" && s.result.findings !== undefined ? ` · ${s.result.findings} finding${s.result.findings === 1 ? "" : "s"}` : ""}
                      {s.attempts > 1 && s.status !== "done" ? ` · attempt ${s.attempts}` : ""}
                    </span>
                    {s.error && s.status === "failed" && <span className="applist__meta wf__error">{s.error}</span>}
                  </div>
                  <Tag tone={TONE[s.status]} icon={Icon}>{WORD[s.status]}</Tag>
                  {can && s.status === "waiting" && <button className="btn btn--primary btn--sm" disabled={busy} onClick={() => act(() => api.completeStep(projectId, s.id))}>Mark done</button>}
                  {can && s.status === "failed" && <button className="btn btn--tertiary btn--sm" disabled={busy} onClick={() => act(() => api.retryStep(projectId, s.id))}>Try again <Renew size={16} aria-hidden /></button>}
                </li>
              );
            })}
          </ul>
        </>
      )}
      {can && r !== undefined && state === "in_review" && (
        <div className="form-actions" style={{ marginTop: 16 }}>
          {!confirm
            ? <button className="btn btn--tertiary" disabled={busy} onClick={() => (r ? setConfirm(true) : act(() => api.runWorkflow(projectId)))}>{r ? "Run again" : "Run the workflow"} <Renew size={16} aria-hidden /></button>
            : (
              <>
                <span className="helper">This cancels the current run and replaces what the checks found with a new result.</span>
                <button className="btn btn--primary btn--sm" disabled={busy} onClick={() => act(() => api.runWorkflow(projectId))}>Run again</button>
                <button className="btn btn--ghost btn--sm" onClick={() => setConfirm(false)}>Cancel</button>
              </>
            )}
        </div>
      )}
    </section>
  );
}
