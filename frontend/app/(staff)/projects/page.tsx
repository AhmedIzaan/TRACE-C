"use client";

import { Add, ArrowRight, Search } from "@/components/icons";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { Empty, LoadError, Notice, PageHead, Segmented, TableSkeleton, Tag } from "@/components/ui";
import { api, STAFF_STATE } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { fmtDate, plural } from "@/lib/format";
import { staffGroup, stateTone, type StaffListGroup } from "@/lib/projects";
import { rowKeys } from "@/lib/rows";
import { useMay } from "@/lib/may";
import { useApi } from "@/lib/useApi";
import { useUrlTab } from "@/lib/useUrlTab";

const LISTS = ["all", "intake", "progress", "waiting", "closed"] as const;

function Projects() {
  const router = useRouter();
  const { active } = useCounty();
  const projects = useApi("projects", api.projects);
  const may = useMay();
  const closedToRoot = active?.role === "platform" && !!projects.error && !projects.data;     // no support grant here: the API answers 404 (T1.4)
  const [q, setQ] = useState("");
  const [group, setGroup] = useUrlTab<(typeof LISTS)[number]>(LISTS);
  const needle = q.trim().toLowerCase();
  const all = projects.data ?? [];
  const of = (g: StaffListGroup) => all.filter((p) => staffGroup(p.state) === g).length;
  const rows = all.filter((p) => (group === "all" || staffGroup(p.state) === group)).filter((p) => !needle || `${p.name} ${p.jurisdiction} ${p.address ?? ""} ${p.record_number ?? ""} ${p.applicant_name ?? ""} ${p.permit_type ?? ""}`.toLowerCase().includes(needle));

  return (
    <div className="page dashpage">
      <PageHead title="Applications"
        sub="Each project is one permit application: the application form and the documents submitted with it."
        actions={closedToRoot || !may("project.create") ? undefined : <Link href="/projects/new" className="btn btn--primary">New application <Add size={16} aria-hidden /></Link>} />

      {closedToRoot && (
        <Notice tone="blue" title={`You can set up ${active?.name}, not open its applications.`}
          action={<Link href="/settings/permit-types" className="btn btn--tertiary btn--sm">Permit types <ArrowRight size={16} aria-hidden /></Link>}>
          Platform staff configure a county at any time (Permit types, County). Its applications open only while a county admin has given you a support grant (Members, Support access).
        </Notice>
      )}
      {projects.error && !projects.data && !closedToRoot && <LoadError what="applications" message={projects.error} onRetry={projects.reload} />}
      {projects.loading && !projects.data && <TableSkeleton rows={4} cols={4} />}
      {projects.data && projects.data.length === 0 && (
        <Empty title="No applications yet" action={<Link href="/projects/new" className="btn btn--primary">Record the first application <ArrowRight size={16} aria-hidden /></Link>}>
          Applicants submit them online, or you can record one that arrived on paper or by email. They are listed here once they come in.
        </Empty>
      )}
      {projects.data && projects.data.length > 0 && (
        <>
          <div className="tools">
            <div className="input-wrap">
              <Search size={16} aria-hidden />
              <input className="input input--search" placeholder="Name, record number or address" aria-label="Filter applications" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <Segmented label="Show applications" value={group} onChange={setGroup} options={[
              { value: "all", label: "All", count: all.length }, { value: "intake", label: "At intake", count: of("intake") }, { value: "progress", label: "In progress", count: of("progress") },
              { value: "waiting", label: "Waiting", count: of("waiting") }, { value: "closed", label: "Closed", count: of("closed") }]} />
            <span className="count-line">{plural(rows.length, "application")}</span>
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
                    <td>{p.state && <Tag tone={stateTone(p.state)}>{STAFF_STATE[p.state]}</Tag>}{p.processing_failed && <> <Tag tone="red">Processing failed</Tag></>}</td>
                    <td className="shrink" data-col="mid">{fmtDate(p.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && <Empty scene="search" title="No applications match">Clear the filter to see all applications.</Empty>}
        </>
      )}
    </div>
  );
}

export default function ProjectsPage() {
  return <Suspense fallback={<div className="page dashpage"><TableSkeleton rows={4} cols={4} /></div>}><Projects /></Suspense>;
}
