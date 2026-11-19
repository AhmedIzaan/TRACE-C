"use client";

import {
  ArrowLeft, Catalog, Chat, Checkmark, Compare, Version, DocumentMultiple_01, Flag, Link as LinkIcon, Notebook, Settings, Table, TaskApproved,
} from "@carbon/icons-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ComponentType } from "react";
import { factNeedsCheck, noteNeedsCheck, ProjectDataProvider, useProjectData } from "@/lib/data";
import { QueueProvider } from "@/lib/queue";
import { ViewerProvider, useViewer } from "@/lib/viewer";
import { Skeleton, Tag } from "./ui";
import { STAFF_STATE } from "@/lib/api";
import ProcessingNotice from "@/components/ProcessingNotice";
import TaskBar from "./TaskBar";
import ViewerPanel from "./ViewerPanel";

type NavItem = { href: string; label: string; icon: ComponentType<{ size?: number | string }>; todo?: number };

function SideNav() {
  const { id, project, sheets, links, notes, facts, compare, findings, findingsApi, documents, checked, needsCheck, linkFinding, isCompareTodo } = useProjectData();
  const path = usePathname();
  const base = `/projects/${id}`;

  const count = <T,>(list: T[] | undefined, test: (t: T) => boolean, tick: (t: T) => string) =>
    list ? list.filter((t) => test(t) && !checked.has(tick(t))).length : undefined;
  const drawingDoc = new Set((documents.data ?? []).filter((d) => d.kind === "drawing_set").map((d) => d.id));

  const items: NavItem[] = [
    ...(project.data?.state && project.data.state !== "in_review"
      ? [{ href: `${base}/intake`, label: "Intake", icon: TaskApproved, todo: project.data.state === "intake" ? 1 : undefined } as NavItem] : []),
    { href: base, label: "Findings", icon: Flag, todo: findingsApi.data ? findings.filter((f) => !checked.has(f.id)).length : undefined },
    { href: `${base}/sheets`, label: "Sheets", icon: DocumentMultiple_01, todo: count(sheets.data, needsCheck, (s) => `sheet:${s.id}`) },
    { href: `${base}/references`, label: "References", icon: LinkIcon, todo: count(links.data, (l) => l.kind === "reference" && !!linkFinding(l), (l) => `link:${l.id}`) },
    { href: `${base}/notes`, label: "Notes", icon: Notebook, todo: count(notes.data, noteNeedsCheck, (n) => `note:${n.id}`) },
    { href: `${base}/reports`, label: "Reports", icon: Catalog },
    { href: `${base}/values`, label: "Design values", icon: Table, todo: count(facts.data?.filter((f) => drawingDoc.has(f.document_id)), factNeedsCheck, (f) => f.id) },
    ...((project.data?.cycle ?? 1) > 1 ? [{ href: `${base}/versions`, label: "Versions", icon: Version } as NavItem] : []),
    { href: `${base}/comments`, label: "Comments", icon: Chat },
    { href: `${base}/compare`, label: "Compare", icon: Compare, todo: count(compare.data, (r) => isCompareTodo(r.topic), (r) => `cmp:${r.topic}`) },
  ];

  return (
    <nav className="sidenav" aria-label="Project">
      <div className="sidenav__project">
        <Link href="/" className="sidenav__back"><ArrowLeft size={16} aria-hidden /> All projects</Link>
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
      <ul className="sidenav__list">
        {items.map(({ href, label, icon: Icon, todo }) => {
          const current = href === base ? path === base : path.startsWith(href);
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
      <ul className="sidenav__list sidenav__list--foot">
        <li>
          <Link href={`${base}/setup`} className="sidenav__link" aria-current={path.startsWith(`${base}/setup`) ? "page" : undefined} title="Files and processing">
            <Settings size={20} aria-hidden /><span className="sidenav__label">Files and processing</span>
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
