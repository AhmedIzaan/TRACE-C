"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { api, datasetName, label } from "@/lib/api";
import type { Job } from "@/lib/types";
import { Badge, Loading, Notice } from "./ui";
export function Jobs({ compact = false }: { compact?: boolean }) {
  const [jobs, setJobs] = useState<Job[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api
      .jobs()
      .then((r) => {
        if (active) {
          if (!Array.isArray(r.jobs)) {
            setError("Invalid job response");
            return;
          }
          setJobs(r.jobs.sort((a, b) => b.created_at - a.created_at));
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, []);
  return (
    <>
      <div
        className={compact ? "section-heading recent-heading" : "page-heading"}
      >
        <div className="eyebrow">EXTRACTION HISTORY</div>
        {compact ? (
          <h2>Recent extraction runs</h2>
        ) : (
          <h1>Every run, traceable.</h1>
        )}
        <p>
          Current jobs and validated saved artifacts. Opening a result never
          triggers inference.
        </p>
      </div>
      {error ? (
        <Notice error>{error}</Notice>
      ) : !jobs ? (
        <Loading />
      ) : !jobs.length ? (
        <Notice>
          No extraction jobs yet.{" "}
          <Link href="/samples">Open a sample to begin.</Link>
        </Notice>
      ) : (
        <div className="jobs-table">
          <table>
            <thead>
              <tr>
                <th>Job / source sample</th>
                <th>Dataset</th>
                <th>Status</th>
                <th>Execution</th>
                <th>Created</th>
                <th>Review</th>
              </tr>
            </thead>
            <tbody>
              {(compact ? jobs.slice(0, 3) : jobs).map((j) => (
                <tr key={j.job_id}>
                  <td>
                    <code>{j.job_id}</code>
                    <small>{j.sample_id}</small>
                  </td>
                  <td>{datasetName(j.dataset_id)}</td>
                  <td>
                    <Badge value={j.status} />
                  </td>
                  <td>
                    {j.historical
                      ? "Historical saved artifact"
                      : "Workspace run"}
                  </td>
                  <td>{new Date(j.created_at * 1000).toLocaleString()}</td>
                  <td>
                    <Link className="source-link" href={"/jobs/" + j.job_id}>
                      Open{" "}
                      {label(j.status) === "Running" ? "progress" : "results"} ↗
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
