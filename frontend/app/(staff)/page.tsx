"use client";

import { Add, ArrowRight, Search } from "@carbon/icons-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import FirstRun from "@/components/FirstRun";
import { Empty, LoadError, Notice, PageHead, Segmented, TableSkeleton, Tag } from "@/components/ui";
import { api, STAFF_STATE } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { fmtDate, plural } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useApi } from "@/lib/useApi";

export default function Projects() {
  const router = useRouter();
  const { active } = useCounty();
  const projects = useApi("projects", api.projects);
  const closedToRoot = active?.role === "platform" && !!projects.error && !projects.data;     // no support grant here: the API answers 404 (T1.4)
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<"all" | "now" | "waiting" | "closed">("all");
  const needle = q.trim().toLowerCase();
  // Where a project is, in the words staff use: work for us now, waiting on the applicant, finished.
  const groupOf = (s: string | null | undefined) => (s === "approved" || s === "withdrawn" || s === "expired" ? "closed" : s === "corrections_sent" || s === "returned" ? "waiting" : "now");
  const all = projects.data ?? [];
  const counts = { all: all.length, now: all.filter((p) => groupOf(p.state) === "now").length, waiting: all.filter((p) => groupOf(p.state) === "waiting").length, closed: all.filter((p) => groupOf(p.state) === "closed").length };
  const rows = all.filter((p) => (group === "all" || groupOf(p.state) === group)).filter((p) => !needle || `${p.name} ${p.jurisdiction} ${p.address ?? ""} ${p.record_number ?? ""} ${p.applicant_name ?? ""} ${p.permit_type ?? ""}`.toLowerCase().includes(needle));

  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="Projects"
        sub="Each project is one permit application: the application form and the documents submitted with it."
        actions={closedToRoot ? undefined : <Link href="/projects/new" className="btn btn--primary">New project <Add size={16} aria-hidden /></Link>} />

      {!closedToRoot && projects.data && <FirstRun hasProjects={projects.data.length > 0} />}

      {closedToRoot && (
        <Notice tone="blue" title={`You can set up ${active?.name}, not open its applications.`}
          action={<Link href="/settings/permit-types" className="btn btn--tertiary btn--sm">Permit types <ArrowRight size={16} aria-hidden /></Link>}>
          Platform staff configure a county at any time (Permit types, County). Its applications open only while a county admin has given you a support grant (Members, Support access).
        </Notice>
      )}
      {projects.error && !projects.data && !closedToRoot && <LoadError what="projects" message={projects.error} onRetry={projects.reload} />}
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
              <input className="input input--search" placeholder="Filter by name, record number, address or applicant" aria-label="Filter projects" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Segmented label="Show projects" value={group} onChange={setGroup} options={[
              { value: "all", label: "All", count: counts.all }, { value: "now", label: "With us", count: counts.now },
              { value: "waiting", label: "Waiting", count: counts.waiting }, { value: "closed", label: "Closed", count: counts.closed }]} />
            <span className="count-line">{plural(rows.length, "project")}</span>
          </div>
          <div className="tablewrap" onKeyDown={rowKeys}>
            <table className="dt">
              <thead><tr><th>Name</th><th data-col="mid">Jurisdiction</th><th data-col="mid">Submission</th><th>Status</th><th className="shrink" data-col="mid">Created</th></tr></thead>
              <tbody>
                {rows.map((p, i) => (
                  <tr key={p.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} onClick={() => router.push(`/projects/${p.id}`)}>
                    <td><Link href={`/projects/${p.id}`} onClick={(e) => e.stopPropagation()}>{p.name}</Link>{p.priority === "expedited" && <> <Tag tone="red">Expedited</Tag></>}{p.record_number && <div className="helper mono" title="Record number">{p.record_number}</div>}{p.address && <div className="helper">{p.address}</div>}</td>
                    <td data-col="mid">{p.jurisdiction}</td>
                    <td data-col="mid">{p.submission_type === "resubmittal" ? <Tag tone="blue">Resubmittal, cycle {p.cycle}</Tag> : <Tag>Initial</Tag>}</td>
                    <td>{p.state && <Tag tone={p.state === "intake" ? "blue" : p.state === "returned" || p.state === "corrections_sent" ? "yellow" : p.state === "approved" ? "green" : "gray"}>{STAFF_STATE[p.state]}</Tag>}{p.processing_failed && <> <Tag tone="red">Processing failed</Tag></>}</td>
                    <td className="shrink" data-col="mid">{fmtDate(p.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && <Empty scene="search" title="No projects match">Clear the filter to see all projects.</Empty>}
        </>
      )}
    </div>
  );
}
