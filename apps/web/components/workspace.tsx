"use client";
import { useEffect, useState, useRef } from "react";
import Link from "next/link";
import { api, datasetName, label, ApiError, sampleTitle } from "@/lib/api";
import type { Job, Point, Results, Sample } from "@/lib/types";
import { SourceViewer } from "./source-viewer";
import { EvidencePanel } from "./evidence";
import { Pipeline } from "./pipeline";
import { Loading, Notice, Badge } from "./ui";
const terminal = new Set(["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"]);
export function Workspace({
  sampleId,
  jobId,
}: {
  sampleId?: string;
  jobId?: string;
}) {
  const [sample, setSample] = useState<Sample>();
  const [job, setJob] = useState<Job>();
  const [result, setResult] = useState<Results>();
  const [past, setPast] = useState<Job[]>([]);
  const [selected, setSelected] = useState<Point[] | null>(null);
  const [error, setError] = useState("");
  const [historyError, setHistoryError] = useState("");
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const [mobile, setMobile] = useState("source");
  const [generation, setGeneration] = useState(0);
  useEffect(() => {
    let alive = true;
    let sourceReady = false;
    (async () => {
      try {
        // Display the source without waiting for expensive historical replay validation.
        if (sampleId) {
          const initial = await api.sample(sampleId);
          if (!initial.sides || !Object.keys(initial.sides).length)
            throw new Error("Invalid sample response");
          if (alive) setSample(initial);
          sourceReady = true;
        }
        let id = sampleId;
        if (jobId) {
          let found: Job;
          try {
            found = await api.status(jobId);
          } catch (e) {
            if (!(e instanceof ApiError && e.status === 404)) throw e;
            const history = await api.jobs();
            const archived = history.jobs.find((j) => j.job_id === jobId);
            if (!archived) throw new Error("Job unavailable");
            found = archived;
          }
          if (alive) setJob(found);
          id = found.sample_id;
        }
        if (!id) throw new Error("No sample associated with this job");
        const s = sampleId ? undefined : await api.sample(id);
        if (s && (!s.sides || !Object.keys(s.sides).length))
          throw new Error("Invalid sample response");
        if (s && alive) setSample(s);
        sourceReady = true;
        const all = await api.jobs();
        if (!Array.isArray(all.jobs)) throw new Error("Invalid job response");
        if (alive) {
          setPast(all.jobs.filter((j) => j.sample_id === id));
          setHistoryError("");
        }
      } catch (e) {
        if (alive) {
          if (sourceReady)
            setHistoryError(
              "Saved-run history is unavailable. Source inspection and extraction remain available.",
            );
          else setError((e as Error).message);
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [sampleId, jobId]);
  useEffect(() => {
    if (!job) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const id = job.job_id;
    const historical = !!job.historical;
    async function poll() {
      try {
        let current = job!;
        if (!historical) {
          current = await api.status(id);
          if (!stopped) setJob(current);
        }
        try {
          const next = await api.results(id, historical);
          if (!stopped) {
            setResult(next);
            setError("");
          }
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 409)) throw e;
        }
        if (!stopped && !historical && !terminal.has(current.status))
          timer = setTimeout(poll, 2000);
      } catch (e) {
        if (!stopped) {
          setError((e as Error).message);
          if (!historical) timer = setTimeout(poll, 5000);
        }
      }
    }
    poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
    // A job ID/explicit resume change owns the polling session; status updates do not restart it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.job_id, generation]);
  async function run() {
    if (!sample || submitting.current || (job && !terminal.has(job.status)))
      return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      const next = await api.submit(sample.sample_id);
      setResult(undefined);
      setSelected(null);
      setJob(next);
      setGeneration((x) => x + 1);
      setMobile("evidence");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  async function action(type: "cancel" | "resume") {
    if (!job) return;
    setBusy(true);
    try {
      setJob(await api.action(job.job_id, type));
      setGeneration((x) => x + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!sample) return error ? <Notice error>{error}</Notice> : <Loading />;
  const role = Object.keys(sample.sides)[0] as "structural" | "geotechnical";
  const side = result?.sides?.[role];
  const running = job && !terminal.has(job.status);
  return (
    <>
      <div className="workspace-heading">
        <div>
          <Link className="back-link" href="/samples">
            ← Sample library
          </Link>
          <div className="eyebrow">
            {datasetName(sample.dataset_id)} / {role}
          </div>
          <h1>{sampleTitle(sample)}</h1>
          <p>
            Original page {sample.sides[role]!.page_number} · Single-sided
            source sample · Scope unresolved
          </p>
        </div>
        <button
          className="button primary"
          onClick={run}
          disabled={busy || !!running}
        >
          {busy || running
            ? "Extraction in Progress…"
            : "Run Extraction Pipeline"}
          {busy || running ? (
            <span className="action-spinner" aria-hidden="true" />
          ) : (
            <span aria-hidden="true">↗</span>
          )}
        </button>
      </div>
      {error && <Notice error>{error}</Notice>}
      <div className="mobile-tabs">
        <button
          aria-pressed={mobile === "source"}
          onClick={() => setMobile("source")}
        >
          Source
        </button>
        <button
          aria-pressed={mobile === "evidence"}
          onClick={() => setMobile("evidence")}
        >
          Evidence
        </button>
      </div>
      <div className={"workspace-grid mobile-" + mobile}>
        <div className="source-column">
          <SourceViewer sample={sample} selected={selected} />
        </div>
        <section className="evidence-panel" aria-label="Evidence workspace">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">EXTRACTION & REVIEW</div>
              <h2>Evidence workspace</h2>
            </div>
            {job && <Badge value={job.status} />}
          </div>
          {historyError && <Notice>{historyError}</Notice>}
          {!job ? (
            <div className="workspace-empty">
              <span className="empty-cross">⌖</span>
              <h3>Start with the source.</h3>
              <p>
                Use Run Extraction Pipeline above to start a new bounded job.
                Previous runs are available separately below.
              </p>
              <p className="muted">
                Native PDF → PaddleOCR → docTR → Gemini → grounded evidence →
                semantic discovery
              </p>
              <div className="stage-chips">
                <span>Native PDF</span>
                <span>PaddleOCR</span>
                <span>docTR</span>
                <span>Gemini visual inference</span>
              </div>
              <Notice>
                Gemini is a planned pipeline stage. It runs automatically when
                prior server-side consent, reader verification and request
                budgets permit. Otherwise its blocked state is reported
                explicitly.
              </Notice>
            </div>
          ) : (
            <>
              <div className="run-context">
                <strong>
                  {job.historical
                    ? "Historical pilot / saved artifact"
                    : job.reused && job.reuse_kind === "EXISTING_ACTIVE_JOB"
                      ? "Existing active extraction job"
                      : job.reused
                        ? "Validated saved-result replay"
                        : "New extraction attempt"}
                </strong>
                <code>{job.job_id}</code>
                {!job.historical && (
                  <p className="muted">
                    A new job does not reset cloud consent or a consumed request
                    admission. Reader execution is labeled per stage.
                  </p>
                )}
                {result && (
                  <small>
                    {label(result.delivery_kind)} · no engineering approval
                  </small>
                )}
                {job.failure_reason && (
                  <Notice error>{label(job.failure_reason)}</Notice>
                )}
                {job.status === "PARTIAL" && (
                  <Notice>
                    Partial processing. Available observations are retained;
                    unfinished work is not complete.
                  </Notice>
                )}
                {!job.historical && (
                  <div className="job-actions">
                    {running && (
                      <button onClick={() => action("cancel")} disabled={busy}>
                        Cancel job
                      </button>
                    )}
                    {["PARTIAL", "FAILED", "CANCELLED"].includes(
                      job.status,
                    ) && (
                      <button onClick={() => action("resume")} disabled={busy}>
                        Resume supported work
                      </button>
                    )}
                  </div>
                )}
              </div>
              <Pipeline job={job} stages={side?.stages} />
              {side ? (
                <EvidencePanel
                  side={side}
                  onSelect={(points) => {
                    setSelected(points);
                    setMobile("source");
                  }}
                />
              ) : (
                <Notice>
                  {running
                    ? "Waiting for source-bound observations. Partial results appear as stages complete."
                    : "No publishable results are available for this job."}
                </Notice>
              )}
            </>
          )}
          {past.length > 0 && (
            <details className="previous-runs">
              <summary>
                Previous validated runs · separate historical review
              </summary>
              <div className="saved-runs">
                <label>
                  Validated saved runs
                  <select
                    aria-label="Validated saved runs"
                    value={job?.job_id || ""}
                    disabled={!!running}
                    onChange={(e) => {
                      const next = past.find(
                        (j) => j.job_id === e.target.value,
                      );
                      if (next) {
                        setResult(undefined);
                        setJob(next);
                        setGeneration((x) => x + 1);
                      }
                    }}
                  >
                    <option value="">Select a saved run</option>
                    {past.map((j) => (
                      <option key={j.job_id} value={j.job_id}>
                        {j.visual_proposal_count
                          ? "Historical Gemini proposals"
                          : j.historical
                            ? "Historical"
                            : "Saved"}{" "}
                        · {label(j.status)} ·{" "}
                        {new Date(j.created_at * 1000).toLocaleString()}
                      </option>
                    ))}
                  </select>
                </label>
                <small>
                  Read-only history does not repeat inference or grant cloud
                  consent.
                </small>
              </div>
            </details>
          )}
        </section>
      </div>
    </>
  );
}
