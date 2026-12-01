"use client";

import {
  ArrowLeft, Chat, Checkmark, Dashboard, DocumentMultiple_01, Flag, Settings,
} from "@/components/icons";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import type { Icon as IconComponent } from "@/components/icons";
import { ProjectDataProvider, useProjectData } from "@/lib/data";
import { useEvidenceTabs } from "@/lib/evidence";
import { useMay } from "@/lib/may";
import { QueueProvider } from "@/lib/queue";
import { ViewerProvider, useViewer } from "@/lib/viewer";
import { Skeleton, Tag } from "./ui";
import { STAFF_STATE } from "@/lib/api";
import ProcessingNotice from "@/components/ProcessingNotice";
import TaskBar from "./TaskBar";
import ViewerPanel from "./ViewerPanel";

type NavItem = { href: string; label: string; icon: IconComponent; todo?: number; group: "work" | "evidence" };

function SideNav() {
  const { id, project, findings, findingsApi, checked } = useProjectData();
  const evidence = useEvidenceTabs();
  const may = useMay();
  const path = usePathname();
  const base = `/projects/${id}`;
  const left = evidence.some((e) => e.todo !== undefined) ? evidence.reduce((n, e) => n + (e.todo ?? 0), 0) : undefined;
  const inEvidence = evidence.some((e) => path.startsWith(e.href));

  // Two jobs: the review itself (in the order it is done) and the evidence it rests on, which is one place with tabs.
  const items: (NavItem & { on?: boolean })[] = [
    { href: base, label: "Overview", icon: Dashboard, group: "work", todo: project.data?.state === "intake" ? 1 : undefined },
    { href: `${base}/findings`, label: "Findings", icon: Flag, group: "work", todo: findingsApi.data && findings.length > 0 ? findings.filter((f) => !checked.has(f.id)).length : undefined },
    ...(may("comment.read") ? [{ href: `${base}/comments`, label: "Corrections", icon: Chat, group: "work" } as NavItem] : []),
    { href: evidence[0].href, label: "Evidence", icon: DocumentMultiple_01, group: "evidence", todo: left, on: inEvidence },
  ];
  const groups: { id: "work" | "evidence"; label: string }[] = [{ id: "work", label: "Review" }];

  return (
    <nav className="sidenav" aria-label="Application">
      <div className="sidenav__project">
        <Link href="/projects" className="sidenav__back"><ArrowLeft size={16} aria-hidden /> All applications</Link>
        {project.data ? (
          <>
            <p className="sidenav__name">{project.data.name}</p>
            {project.data.record_number && <p className="helper mono" title="Record number">{project.data.record_number}</p>}
            <p className="helper">{project.data.jurisdiction}</p>
            {project.data.state && <p className="sidenav__state"><Tag tone={project.data.state === "approved" ? "green" : project.data.state === "corrections_sent" || project.data.state === "returned" ? "yellow" : project.data.state === "intake" ? "blue" : "gray"}>{STAFF_STATE[project.data.state]}</Tag>{(project.data.cycle ?? 1) > 1 && <span className="helper">Cycle {project.data.cycle}</span>}</p>}
          </>
        ) : (
          <div style={{ display: "grid", gap: 8, marginTop: 12 }}><Skeleton h={18} /><Skeleton w="60%" h={12} /></div>
        )}
      </div>
      {groups.map((g) => (
        <div key={g.id} className="sidenav__group" role="group" aria-labelledby={`sn-${g.id}`}>
          <p id={`sn-${g.id}`} className="sidenav__heading">{g.label}</p>
          <ul className="sidenav__list">
            {items.map(({ href, label, icon: Icon, todo, on }) => {
              const current = on ?? (href === base ? path === base : path.startsWith(href));
              return (
                <li key={href}>
                  <Link href={href} className="sidenav__link" aria-current={current ? "page" : undefined} title={label}>
                    <Icon size={20} aria-hidden />
                    <span className="sidenav__label">{label}</span>
                    {todo !== undefined && (todo > 0
                      ? <span className="sidenav__count">{todo}<span className="sr-only"> to check</span></span>
                      : <Checkmark size={16} className="sidenav__done" aria-label="Nothing to check" />)}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      <ul className="sidenav__list sidenav__list--foot">
        <li>
          <Link href={`${base}/setup`} className="sidenav__link" aria-current={path.startsWith(`${base}/setup`) ? "page" : undefined} title="Files">
            <Settings size={20} aria-hidden /><span className="sidenav__label">Files</span>{project.data?.processing_failed && <span className="sidenav__count">!<span className="sr-only"> a step failed</span></span>}
          </Link>
        </li>
      </ul>
    </nav>
  );
}

function Frame({ id, children }: { id: string; children: React.ReactNode }) {
  const { pageId, expanded } = useViewer();
  // Keep the panel mounted while it slides out.
  const [shown, setShown] = useState<string | null>(pageId);
  useEffect(() => {
    if (pageId) { setShown(pageId); return; }
    const timer = setTimeout(() => setShown(null), 300);
    return () => clearTimeout(timer);
  }, [pageId]);
  return (
    <div className="workspace" data-viewer={pageId ? (expanded ? "wide" : "open") : "closed"}>
      <SideNav />
      <div className="main"><TaskBar projectId={id} /><ProcessingNotice />{children}</div>
      <aside className="viewer" aria-label="Page viewer" inert={!pageId}>
        {shown && <ViewerPanel key="viewer" pageId={shown} />}
      </aside>
    </div>
  );
}

export default function ProjectShell({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <ProjectDataProvider id={id}>
      <QueueProvider>
        <ViewerProvider>
          <Frame id={id}>{children}</Frame>
        </ViewerProvider>
      </QueueProvider>
    </ProjectDataProvider>
  );
}

export function ShellSkeleton() {
  return (
    <div className="workspace" data-viewer="closed">
      <nav className="sidenav" aria-hidden><div className="sidenav__project"><Skeleton h={18} style={{ marginTop: 40 }} /></div></nav>
      <main className="main" />
      <aside className="viewer" />
    </div>
  );
}
