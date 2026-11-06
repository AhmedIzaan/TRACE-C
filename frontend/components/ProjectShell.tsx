"use client";

import {
  ArrowLeft, Catalog, Checkmark, Dashboard, DocumentMultiple_01, Link as LinkIcon, Notebook, Search,
} from "@carbon/icons-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ComponentType } from "react";
import { needsCheck, ProjectDataProvider, useProjectData } from "@/lib/data";
import { QueueProvider } from "@/lib/queue";
import { ViewerProvider, useViewer } from "@/lib/viewer";
import { Skeleton } from "./ui";
import ViewerPanel from "./ViewerPanel";

type NavItem = { href: string; label: string; icon: ComponentType<{ size?: number | string }>; todo?: number };

function SideNav() {
  const { id, project, sheets, links, notes, checked } = useProjectData();
  const path = usePathname();
  const base = `/projects/${id}`;

  const sheetTodo = sheets.data ? sheets.data.filter((s) => needsCheck(s) && !checked.has(`sheet:${s.id}`)).length : undefined;
  const linkTodo = links.data ? links.data.filter((l) => !l.resolved && !checked.has(`link:${l.id}`)).length : undefined;
  const noteTodo = notes.data ? notes.data.filter((n) => n.info.inferred && !checked.has(`note:${n.id}`)).length : undefined;

  const items: NavItem[] = [
    { href: base, label: "Overview", icon: Dashboard },
    { href: `${base}/sheets`, label: "Sheets", icon: DocumentMultiple_01, todo: sheetTodo },
    { href: `${base}/reports`, label: "Reports", icon: Catalog },
    { href: `${base}/references`, label: "References", icon: LinkIcon, todo: linkTodo },
    { href: `${base}/notes`, label: "Notes", icon: Notebook, todo: noteTodo },
    { href: `${base}/search`, label: "Search", icon: Search },
  ];

  return (
    <nav className="sidenav" aria-label="Project">
      <div className="sidenav__project">
        <Link href="/" className="sidenav__back"><ArrowLeft size={16} aria-hidden /> All projects</Link>
        {project.data ? (
          <>
            <p className="sidenav__name">{project.data.name}</p>
            <p className="helper">{project.data.jurisdiction}</p>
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
              <Link href={href} className="sidenav__link" aria-current={current ? "page" : undefined} title={label}
                aria-label={todo ? `${label}, ${todo} to check` : label}>
                <Icon size={20} aria-hidden />
                <span className="sidenav__label">{label}</span>
                {todo !== undefined && (todo > 0
                  ? <span className="sidenav__count" title={`${todo} to check`}>{todo}</span>
                  : <Checkmark size={16} className="sidenav__done" aria-label="Nothing to check" />)}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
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
      <div className="main">{children}</div>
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
          <Frame>{children}</Frame>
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
