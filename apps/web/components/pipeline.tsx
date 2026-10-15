import type { Job, Stage } from "@/lib/types";
import { label } from "@/lib/api";
import { Badge } from "./ui";
export function Pipeline({ job, stages }: { job: Job; stages?: Stage[] }) {
  const rows = stages || Object.values(job.stage_progress || {}).flat();
  const plan = Object.values(job.planned_stages || {}).flat();
  const names = rows.length ? rows.map((s) => s.stage) : plan;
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
            const s = rows[i];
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
                    {s?.safe_reason_code
                      ? label(s.safe_reason_code)
                      : s?.execution_kind
                        ? label(s.execution_kind)
                        : "Awaiting stage report"}
                  </small>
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
