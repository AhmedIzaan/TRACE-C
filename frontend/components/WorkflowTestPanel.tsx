"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Close, Play } from "@/components/icons";
import { LoadError, Notice, Skeleton, Tag } from "@/components/ui";
import { api, type ApiError, type ConfigProblem, type WorkflowGraph, type WorkflowTestEstimate, type WorkflowTestRun, type WorkflowTestStatus, type WorkflowTestStep } from "@/lib/api";
import { fmtDateTime, plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";
import styles from "./workflow-builder.module.css";

/** JSON with object keys sorted, so two graphs compare equal whatever order the server stored their keys in. */
export const stableJson = (value: unknown): string => JSON.stringify(value, (_, v) =>
  v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => a.localeCompare(b))) : v);

export const OUTCOME: Record<WorkflowTestStatus, { word: string; tone: "green" | "gray" | "red" | "blue" | "yellow" }> = {
  done: { word: "Ran", tone: "green" },
  skipped: { word: "Skipped", tone: "gray" },
  failed: { word: "Failed", tone: "red" },
  blocked: { word: "Blocked", tone: "gray" },
  would_wait: { word: "Would wait", tone: "blue" },
  would_send: { word: "Would email", tone: "yellow" },
};

/** One line under a step: what the test found or would have done. */
export function outcomeLine(step: WorkflowTestStep, title: (id: string) => string) {
  const r = step.result;
  if (step.status === "failed") return step.error ?? "Failed";
  if (step.status === "blocked") return `Blocked by ${title(r.blocked_by ?? "")}`;
  if (step.status === "skipped") return `${title(r.condition_id ?? "")} did not match`;
  if (step.kind === "condition") return r.outcome === "matched" ? "Matched" : r.outcome === "not_matched" ? "No match" : `Answer unavailable${r.missing_fields?.length ? ` (${r.missing_fields.join(", ")})` : ""}, checks still run`;
  if (step.status === "would_wait") return `Would wait in the ${(r.queue ?? "").replaceAll("_", " ")} queue`;
  if (step.status === "would_send") return r.count ? `Would email ${plural(r.count, "person", "people")}` : "No one to email";
  if (r.findings !== undefined) return `${plural(r.findings, "finding")} · ${r.new ?? 0} new, ${r.gone ?? 0} gone (live: ${r.live ?? 0})`;
  return "Ran";
}

function Step({ step, title, projectId }: { step: WorkflowTestStep; title: (id: string) => string; projectId: string }) {
  const r = step.result;
  return <li className={styles.testStep}>
    <div className={styles.testStepHead}><strong>{step.title}</strong><Tag tone={OUTCOME[step.status].tone}>{OUTCOME[step.status].word}</Tag></div>
    <span className="helper">{outcomeLine(step, title)}</span>
    {r.items && r.items.length > 0 && <ul className={styles.testList}>
      {r.items.slice(0, 5).map((f) => <li key={f.fingerprint}>{f.sentence}{f.quote ? <span className="helper"> · “{f.quote}”</span> : null}</li>)}
      {r.items.length > 5 && <li className="helper">and {r.items.length - 5} more · <Link href={`/projects/${projectId}/findings`}>live findings</Link></li>}
    </ul>}
    {r.emails && r.emails.length > 0 && <ul className={styles.testList}>
      {r.emails.map((e) => <li key={e.to}>{e.name} · {e.to}<span className="helper"> · “{e.subject}”</span></li>)}
    </ul>}
  </li>;
}

/** Test the working copy on an application (T11.5): choose one, see the cost, run, read each step's outcome. Writes nothing to the application. */
export default function WorkflowTestPanel({ permitKey, graph, open, onClose, onResult }: {
  permitKey: string;
  graph: WorkflowGraph;
  open: boolean;
  onClose: () => void;
  onResult: (test: WorkflowTestRun | null) => void;
}) {
  const samples = useApi(open ? `workflow-test-samples:${permitKey}` : null, () => api.workflowTestSamples(permitKey));
  const [projectId, setProjectId] = useState("");
  const [estimate, setEstimate] = useState<WorkflowTestEstimate | null>(null);
  const [test, setTest] = useState<WorkflowTestRun | null>(null);
  const [error, setError] = useState("");
  const [problems, setProblems] = useState<ConfigProblem[]>([]);
  const [busy, setBusy] = useState(false);
  const choice = { template: graph.key, graph };
  const graphJson = stableJson(graph);
  const chosen = projectId || samples.data?.[0]?.id || "";

  useEffect(() => {
    if (!open || !chosen) return;
    let live = true;
    setEstimate(null);
    api.workflowTestEstimate(permitKey, choice, chosen).then((e) => live && setEstimate(e)).catch(() => live && setEstimate(null));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, chosen, graphJson, permitKey]);

  const running = test?.status === "running";
  useEffect(() => {
    if (!running || !test) return;
    const timer = setInterval(async () => {
      try {
        const next = await api.workflowTest(permitKey, test.id);
        setTest(next);
        if (next.status !== "running") { onResult(next); invalidate(`workflow-tests:${permitKey}`); }
      } catch (e) { setError((e as Error).message); }
    }, 2000);
    return () => clearInterval(timer);
  }, [running, test, permitKey, onResult]);

  async function start() {
    setBusy(true); setError(""); setProblems([]);
    try {
      const started = await api.startWorkflowTest(permitKey, choice, chosen);
      setTest(started);
      onResult(null);
    } catch (e) {
      setError((e as Error).message);
      setProblems((e as ApiError).errors ?? []);
    } finally { setBusy(false); }
  }

  const title = (id: string) => graph.nodes.find((n) => n.id === id)?.title ?? id;
  const stale = test && test.status !== "running" && stableJson(test.graph) !== graphJson;
  const calls = estimate?.model_calls_max ?? 0;

  return <aside className={styles.tester} data-open={open} aria-label="Test run">
    <div className={styles.panelHead}><h3>Test run</h3><button className="btn btn--ghost btn--sm" aria-label="Close test run" onClick={onClose}><Close aria-hidden /></button></div>
    <p className="helper">Runs this working copy on an application. Nothing changes on the application: no findings are saved, no one gets a task or an email.</p>
    {samples.error && !samples.data && <LoadError what="the applications" message={samples.error} onRetry={samples.reload} />}
    {samples.loading && !samples.data && <Skeleton h={40} />}
    {samples.data?.length === 0 && <Notice tone="blue" title="No application to test on">An application can be used once its plans have been read.</Notice>}
    {samples.data && samples.data.length > 0 && <>
      <label className="field"><span className="field__label">Application</span>
        <select className="select" value={chosen} disabled={running} onChange={(e) => setProjectId(e.target.value)}>
          {samples.data.map((s) => <option key={s.id} value={s.id}>{s.name}{s.record_number ? ` · ${s.record_number}` : ""} · v{s.version}</option>)}
        </select>
      </label>
      <p className="helper">
        {!estimate ? "Working out the cost…"
          : calls === 0 ? "No AI requests: the checks that run read data the application already has."
            : `Up to ${plural(calls, "AI request")} for ${plural(estimate.custom_checks, "custom AI check")}. Answers already cached are free.`}
        {estimate && calls > 0 && estimate.budget.blocked && " The county's AI budget is used up, so custom checks will fail."}
        {estimate && calls > 0 && !estimate.model_access && " AI access is off here, so custom checks only work from earlier answers."}
      </p>
      <button className="btn btn--primary btn--sm" disabled={busy || running || !chosen || !estimate} onClick={start}>
        {running ? "Testing…" : calls > 0 ? `Run test (${plural(calls, "AI request")})` : "Run test"} <Play aria-hidden />
      </button>
    </>}
    {error && <Notice tone="red" title={error}>
      {problems.length > 0 && <ul className="problems">{problems.map((p, i) => <li key={i}>{p.message}</li>)}</ul>}
    </Notice>}
    {test && <div className={styles.testResult} role="status" aria-live="polite">
      <p><strong>{test.project_name}</strong> · {fmtDateTime(test.created_at)}</p>
      {running && <p className="helper">Running the checks…</p>}
      {test.status === "failed" && <Notice tone="red" title="The test did not finish">{test.error}</Notice>}
      {stale && <Notice tone="yellow" title="The workflow changed since this test">Run the test again to see the current working copy.</Notice>}
      {test.summary && <p className="helper">
        {plural(test.summary.findings, "finding")} · {test.summary.new} new · {test.summary.gone} gone · {plural(test.summary.emails, "email")} not sent
        {(test.summary.steps.failed ?? 0) > 0 && ` · ${plural(test.summary.steps.failed ?? 0, "step")} failed`}
      </p>}
      {test.steps && test.steps.length > 0 && <ul className={styles.testSteps}>{test.steps.map((s) => <Step key={s.node_id} step={s} title={title} projectId={test.project_id} />)}</ul>}
    </div>}
  </aside>;
}
