"use client";
import { useEffect, useState } from "react";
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
        const all = await api.jobs();
        if (!Array.isArray(all.jobs)) throw new Error("Invalid job response");
        let id = sampleId;
        if (jobId) {
          const found =
            all.jobs.find((j) => j.job_id === jobId) ||
            (await api.status(jobId));
          if (alive) setJob(found);
          id = found.sample_id;
        }
        if (!id) throw new Error("No sample associated with this job");
        const s = sampleId ? undefined : await api.sample(id);
        if (s && (!s.sides || !Object.keys(s.sides).length))
          throw new Error("Invalid sample response");
        if (alive) {
          if (s) setSample(s);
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
    if (!sample) return;
    setBusy(true);
    setError("");
    try {
      const next = await api.submit(sample.sample_id);
      setResult(undefined);
      setSelected(null);
      setJob(next);
      setGeneration((x) => x + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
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
          {busy
            ? "Submitting…"
            : running
              ? "Extraction running"
              : "Run Evidence Extraction"}
          <span aria-hidden="true">↗</span>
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
          {past.length > 0 && (
            <div className="saved-runs">
              <label>
                Validated saved runs
                <select
                  aria-label="Validated saved runs"
                  value={job?.job_id || ""}
                  onChange={(e) => {
                    const next = past.find((j) => j.job_id === e.target.value);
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
          )}
          {!job ? (
            <div className="workspace-empty">
              <span className="empty-cross">⌖</span>
              <h3>Start with the source.</h3>
              <p>
                Run the configured pipeline or open a validated saved run. Every
                observation stays linked to this document region.
              </p>
              <div className="stage-chips">
                <span>Native PDF</span>
                <span>PaddleOCR</span>
                <span>docTR</span>
                <span>Authorized visual proposals</span>
              </div>
              <Notice>
                Gemini is unavailable without prior exact-crop consent. The
                browser cannot authorize a request.
              </Notice>
            </div>
          ) : (
            <>
              <div className="run-context">
                <strong>
                  {job.historical
                    ? "Historical pilot / saved artifact"
                    : job.reused
                      ? "Validated saved-result replay"
                      : "Current extraction job"}
                </strong>
                <code>{job.job_id}</code>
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
        </section>
      </div>
    </>
  );
}
