"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, Project } from "@/lib/api";

export default function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.projects().then(setProjects).catch((e) => setError(e.message));
  }, []);

  return (
    <>
      <div className="row">
        <div>
          <h1>Projects</h1>
          <div className="muted">Each project is one permit application: a form plus its submitted documents.</div>
        </div>
        <div className="spacer" />
        <Link className="button" href="/projects/new">New project</Link>
      </div>
      {error && <p className="error">Could not reach the API: {error}</p>}
      <div className="panel" style={{ marginTop: 18 }}>
        {projects === null && !error && <span className="muted">Loading…</span>}
        {projects?.length === 0 && <span className="muted">No projects yet.</span>}
        {projects && projects.length > 0 && (
          <table className="list">
            <thead><tr><th>Name</th><th>Jurisdiction</th><th>Submission</th><th>Created</th></tr></thead>
            <tbody>
              {projects.map((p) => (
                <tr key={p.id}>
                  <td><Link href={`/projects/${p.id}`}>{p.name}</Link></td>
                  <td>{p.jurisdiction}</td>
                  <td>{p.submission_type === "resubmittal" ? `Resubmittal, cycle ${p.cycle}` : "Initial"}</td>
                  <td>{new Date(p.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
