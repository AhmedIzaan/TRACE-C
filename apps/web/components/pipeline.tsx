import type { Job, Stage } from "@/lib/types";
import { label } from "@/lib/api";
import { Badge } from "./ui";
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
export function Pipeline({ job, stages }: { job: Job; stages?: Stage[] }) {
  const rows = stages || Object.values(job.stage_progress || {}).flat();
  const plan = Object.values(job.planned_stages || {}).flat();
  const names = [...new Set([...plan, ...rows.map((s) => s.stage)])];
  return (
    <section className="pipeline">
      <div className="section-heading">
        <div>
          <h3>Extraction pipeline</h3>
          <p>Server-reported stages. No estimated progress.</p>
        </div>
        <Badge value={job.status} />
      </div>
      {!names.length ? (
        <p className="muted">Waiting for the backend stage plan.</p>
      ) : (
        <ol>
          {names.map((name, i) => {
            const s = rows.find((row) => row.stage === name);
            return (
              <li key={name + "-" + i}>
                <span
                  className={
                    "stage-dot " + (s?.status === "RUNNING" ? "running" : "")
                  }
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div>
                  <strong>{label(name)}</strong>
                  <small>
                    {s?.status === "NOT_AUTHORIZED"
                      ? "Provider not executed · authorization required"
                      : s?.execution_kind
                        ? label(s.execution_kind)
                        : "Awaiting stage report"}
                  </small>
                  {s?.safe_reason_code && (
                    <small>{label(s.safe_reason_code)}</small>
                  )}
                  {s?.started_at && (
                    <small>
                      Started{" "}
                      {new Date(s.started_at * 1000).toLocaleTimeString()}
                      {s.finished_at
                        ? ` · ended ${new Date(s.finished_at * 1000).toLocaleTimeString()}`
                        : ""}
                    </small>
                  )}
                  {s?.source_token_ids && (
                    <small>
                      {s.source_token_ids.length} source observations
                    </small>
                  )}
                  {s?.model != null && (
                    <small>Reader: {readerLabel(s.model)}</small>
                  )}
                </div>
                <div className="stage-state">
                  <Badge value={s?.status || "QUEUED"} />
                  {s?.runtime_seconds != null && (
                    <small>{s.runtime_seconds.toFixed(2)} s</small>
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
