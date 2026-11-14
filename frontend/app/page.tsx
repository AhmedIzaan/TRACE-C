"use client";

import { Add, ArrowRight, Search } from "@carbon/icons-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Empty, LoadError, PageHead, TableSkeleton, Tag } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate, plural } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useApi } from "@/lib/useApi";

export default function Projects() {
  const router = useRouter();
  const projects = useApi("projects", api.projects);
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const rows = (projects.data ?? []).filter((p) => !needle || `${p.name} ${p.jurisdiction} ${p.address ?? ""}`.toLowerCase().includes(needle));

  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="Projects"
        sub="Each project is one permit application: the application form and the documents submitted with it."
        actions={<Link href="/projects/new" className="btn btn--primary">New project <Add size={16} aria-hidden /></Link>} />

      {projects.error && !projects.data && <LoadError what="projects" message={projects.error} onRetry={projects.reload} />}
      {projects.loading && !projects.data && <TableSkeleton rows={4} cols={4} />}
      {projects.data && projects.data.length === 0 && (
        <Empty title="No projects yet" action={<Link href="/projects/new" className="btn btn--primary">Create the first project <ArrowRight size={16} aria-hidden /></Link>}>
          Create a project, upload the drawings and geotechnical reports, then run extraction to review them here.
        </Empty>
      )}
      {projects.data && projects.data.length > 0 && (
        <>
          <div className="tools">
            <div className="input-wrap">
              <Search size={16} aria-hidden />
              <input className="input input--search" placeholder="Filter by name, jurisdiction or address" aria-label="Filter projects" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <span className="count-line">{plural(rows.length, "project")}</span>
          </div>
          <div className="tablewrap" onKeyDown={rowKeys}>
            <table className="dt">
              <thead><tr><th>Name</th><th>Jurisdiction</th><th>Submission</th><th className="shrink">Created</th></tr></thead>
              <tbody>
                {rows.map((p, i) => (
                  <tr key={p.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} onClick={() => router.push(`/projects/${p.id}`)}>
                    <td><Link href={`/projects/${p.id}`} onClick={(e) => e.stopPropagation()}>{p.name}</Link>{p.record_number && <div className="helper mono" title="Record number">{p.record_number}</div>}{p.address && <div className="helper">{p.address}</div>}</td>
                    <td>{p.jurisdiction}</td>
                    <td>{p.submission_type === "resubmittal" ? <Tag tone="blue">Resubmittal, cycle {p.cycle}</Tag> : <Tag>Initial</Tag>}</td>
                    <td className="shrink">{fmtDate(p.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && <Empty title="No projects match">Clear the filter to see all projects.</Empty>}
        </>
      )}
    </div>
  );
}
