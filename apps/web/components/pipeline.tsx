"use client";
import { useEffect, useState } from "react";
import type { Job, Stage } from "@/lib/types";
import { label } from "@/lib/api";
import { Badge } from "./ui";
import { Icon, type IconName } from "./icons";

function readerLabel(value: unknown) {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object") return "Not reported";
  const record = value as Record<string, unknown>;
  return (
    [
      record.engine,
      record.engine_version,
      record.model_name,
      record.model_version,
    ]
      .filter((part): part is string => typeof part === "string")
      .join(" · ") || "See validated reader observations"
  );
}
const stageTitles: Record<string, string> = {
  NATIVE_EXTRACTION: "Native PDF extraction",
  PADDLE_OCR: "PaddleOCR recognition",
  DOCTR_VERIFICATION: "docTR independent verification",
  OCR_ROUTING: "OCR routing",
};
const descriptions: Record<string, string> = {
  SOURCE_VALIDATION: "Validate the registered document and crop integrity.",
  NATIVE_EXTRACTION: "Read embedded text from the registered source region.",
  OCR_ROUTING: "Determine the applicable bounded reader stages.",
  PADDLE_OCR: "Primary recognition within the registered source region.",
  DOCTR_VERIFICATION:
    "Independent reading; agreement is not engineering approval.",
  GEMINI_VISUAL:
    "Server-orchestrated visual interpretation; proposals remain review-only.",
  GEMINI_VISUAL_INFERENCE:
    "Server-orchestrated visual interpretation; proposals remain review-only.",
  EVIDENCE_EXTRACTION: "Apply existing source-grounding and evidence rules.",
  SEMANTIC_DISCOVERY:
    "Discover source-linked semantic proposals where supported.",
  RESULT_VALIDATION:
    "Validate result integrity and preserve unresolved states.",
};
function presentation(status: string): { tone: string; icon: IconName } {
  if (status === "RUNNING") return { tone: "active", icon: "activity" };
  if (status === "SUCCEEDED") return { tone: "success", icon: "check" };
  if (["FAILED", "INTERRUPTED", "CANCELLED"].includes(status))
    return { tone: "failure", icon: "alert" };
  if (["REVIEW_REQUIRED", "PARTIAL", "AMBIGUOUS"].includes(status))
    return { tone: "review", icon: "alert" };
  if (
    [
      "NOT_AUTHORIZED",
      "DEFERRED",
      "NOT_APPLICABLE",
      "SKIPPED_BY_ROUTING",
      "SKIPPED",
    ].includes(status)
  )
    return { tone: "held", icon: "pause" };
  return { tone: "pending", icon: "clock" };
}
function StageTime({ stage }: { stage: Stage }) {
  const [now, setNow] = useState(() => Date.now());
  const running = stage.status === "RUNNING" && stage.started_at != null;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  // Only elapsed wall time from the server's timestamp; never estimated progress.
  if (running)
    return (
      <span className="stage-time">
        {Math.max(0, Math.floor(now / 1000 - stage.started_at!))} s elapsed
      </span>
    );
  if (stage.runtime_seconds != null)
    return (
      <span className="stage-time">{stage.runtime_seconds.toFixed(2)} s</span>
    );
  return null;
}
export function Pipeline({ job, stages }: { job: Job; stages?: Stage[] }) {
  const rows = stages || Object.values(job.stage_progress || {}).flat();
  const plan = Object.values(job.planned_stages || {}).flat();
  const names = [...new Set([...plan, ...rows.map((s) => s.stage)])];
  const active = rows.filter((s) => s.status === "RUNNING");
  const announcement = [
    label(job.status),
    ...active.map((s) => stageTitles[s.stage] || label(s.stage)),
  ].join(" · ");
  return (
    <section className="pipeline" aria-label="Extraction pipeline">
      <div className="section-heading">
        <div>
          <div className="eyebrow">EXECUTION JOURNAL</div>
          <h3>Extraction pipeline</h3>
          <p>Actual backend stages · no estimated progress</p>
        </div>
        <Badge value={job.status} />
      </div>
      <p
        className="sr-only"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {announcement}
      </p>
      {!names.length ? (
        <p className="muted">Waiting for the backend stage plan.</p>
      ) : (
        <ol className="stage-timeline">
          {names.map((name, i) => {
            const s = rows.find((row) => row.stage === name);
            const status = s?.status || "QUEUED";
            const { tone, icon } = presentation(status);
            return (
              <li
                key={name}
                className={"pipeline-stage stage-" + tone}
                data-state={status}
                aria-current={status === "RUNNING" ? "step" : undefined}
              >
                <span className="stage-indicator">
                  <Icon name={icon} />
                </span>
                <div className="stage-body">
                  <div className="stage-heading">
                    <strong>{stageTitles[name] || label(name)}</strong>
                    <Badge value={status} />
                  </div>
                  <p className="stage-description">
                    {s?.safe_reason_code
                      ? label(s.safe_reason_code)
                      : status === "NOT_AUTHORIZED"
                        ? "Provider not executed · authorization required"
                        : descriptions[name] ||
                          "Source-bound processing reported by the backend."}
                  </p>
                  {status === "NOT_AUTHORIZED" && s?.safe_reason_code && (
                    <p className="stage-description">
                      Provider not executed · authorization required
                    </p>
                  )}
                  <div className="stage-meta">
                    <span>
                      {s?.execution_kind
                        ? label(s.execution_kind)
                        : s
                          ? "Execution kind not reported"
                          : "Awaiting stage report"}
                    </span>
                    {s && <StageTime stage={s} />}
                  </div>
                  {s &&
                    (s.started_at != null ||
                      s.model != null ||
                      s.source_token_ids != null) && (
                      <details className="stage-details">
                        <summary>
                          Stage details{" "}
                          <span className="stage-order">
                            {String(i + 1).padStart(2, "0")}
                          </span>
                        </summary>
                        <dl>
                          {s.started_at != null && (
                            <>
                              <dt>Started</dt>
                              <dd>
                                {new Date(
                                  s.started_at * 1000,
                                ).toLocaleTimeString()}
                              </dd>
                            </>
                          )}
                          {s.finished_at != null && (
                            <>
                              <dt>Finished</dt>
                              <dd>
                                {new Date(
                                  s.finished_at * 1000,
                                ).toLocaleTimeString()}
                              </dd>
                            </>
                          )}
                          {s.source_token_ids != null && (
                            <>
                              <dt>Observations</dt>
                              <dd>
                                {s.source_token_ids.length} source observations
                              </dd>
                            </>
                          )}
                          {s.model != null && (
                            <>
                              <dt>Reader</dt>
                              <dd>{readerLabel(s.model)}</dd>
                            </>
                          )}
                        </dl>
                      </details>
                    )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
