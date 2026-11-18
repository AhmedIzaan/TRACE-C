"use client";

import { Building, Document, Logout, Chat, Search, Settings, Task, UserMultiple } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useApi } from "@/lib/useApi";

function Mark() {
  return (
    <svg className="topbar__mark" viewBox="0 0 24 24" aria-hidden>
      <rect width="24" height="24" fill="#0f62fe" />
      <rect x="5.5" y="5.5" width="13" height="13" fill="none" stroke="#fff" strokeWidth="1.5" />
      <rect x="9" y="9" width="6" height="6" fill="#fff" />
    </svg>
  );
}

function ProjectSearch({ id }: { id: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const pathname = usePathname();
  const onSearch = pathname.endsWith("/search");
  const [q, setQ] = useState(onSearch ? params.get("q") ?? "" : "");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || (e.target as HTMLElement).closest("input, textarea, select")) return;
      e.preventDefault();
      input.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { if (onSearch) setQ(params.get("q") ?? ""); }, [onSearch, params]);

  return (
    <form className="topbar__search" role="search" aria-label="Search this project" onSubmit={(e) => {
      e.preventDefault();
      if (q.trim()) router.push(`/projects/${id}/search?q=${encodeURIComponent(q.trim())}`);
    }}>
      <Search size={16} aria-hidden />
      <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search every page (press /)" aria-label="Search every page of this project" />
    </form>
  );
}

/** The county the workspace works in: its name (and logo), or, for a user with a role in several counties, a picker (T3.1). */
function CountyPicker() {
  const { counties, active, choose } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const branding = access.data?.branding;
  const name = branding?.display_name || active?.name;
  // The county's colour is a 3px line under the bar (and the contrast of white text on it was checked when it was saved).
  useEffect(() => {
    const root = document.documentElement;
    if (branding?.primary_color) root.style.setProperty("--county-color", branding.primary_color); else root.style.removeProperty("--county-color");
    return () => { root.style.removeProperty("--county-color"); };
  }, [branding?.primary_color]);
  if (!active) return null;
  return (
    <span className="county" title={name}>
      {branding?.logo && <img className="county__logo" src={api.logoUrl(branding.logo)} alt="" />}
      {counties.length > 1 ? (
        <label className="county__pick">
          <span className="sr-only">County</span>
          <select className="select select--bar" value={active.slug} onChange={(e) => choose(e.target.value)}>
            {counties.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
          </select>
        </label>
      ) : <span className="county__name">{name}</span>}
    </span>
  );
}

/** Who is logged in, the county and the way out. The request also sends a visitor with no session to /login (api.ts). */
function User() {
  const me = useApi("me", api.me);
  const { active } = useCounty();
  const access = useApi(me.data && active ? `access:${active.slug}` : null, api.access);   // a user with no role in the county gets an error here: no links
  const admin = !!access.data?.actions.includes("member.manage");
  const config = !!access.data?.actions.includes("config.read");
  const countySettings = !!access.data?.actions.includes("settings.read");
  const queues = !!access.data?.actions.includes("queue.manage");
  const templates = !!access.data?.actions.includes("template.read");
  const reports = !!access.data?.actions.includes("report.read");
  const usage = !!access.data?.actions.includes("usage.read");
  const myWork = !!access.data?.actions.includes("task.read");
  async function logout() {
    await api.logout().catch(() => {});
    window.location.assign("/login");       // a full load: nothing of this user stays in memory
  }
  if (!me.data) return null;
  return (
    <div className="topbar__user">
      <CountyPicker />
      {me.data.is_platform_root && <Link href="/platform" className="btn btn--ghost btn--sm">Platform <Building size={16} aria-hidden /></Link>}
      {myWork && <Link href="/queue" className="btn btn--ghost btn--sm">My work <Task size={16} aria-hidden /></Link>}
      {config && <Link href="/settings/permit-types" className="btn btn--ghost btn--sm">Permit types <Document size={16} aria-hidden /></Link>}
      {countySettings && <Link href="/settings/county" className="btn btn--ghost btn--sm">County <Settings size={16} aria-hidden /></Link>}
      {usage && <Link href="/usage" className="btn btn--ghost btn--sm">AI usage <Settings size={16} aria-hidden /></Link>}
      {reports && <Link href="/reports" className="btn btn--ghost btn--sm">Reports <Task size={16} aria-hidden /></Link>}
      {templates && <Link href="/settings/templates" className="btn btn--ghost btn--sm">Standard comments <Chat size={16} aria-hidden /></Link>}
      {queues && <Link href="/settings/queues" className="btn btn--ghost btn--sm">Queues <UserMultiple size={16} aria-hidden /></Link>}
      {admin && <Link href="/members" className="btn btn--ghost btn--sm">Members <UserMultiple size={16} aria-hidden /></Link>}
      <span title={me.data.email}>{me.data.name}</span>
      <button className="btn btn--ghost btn--sm" onClick={logout}>Log out <Logout size={16} aria-hidden /></button>
    </div>
  );
}

function TopBarInner() {
  const { id } = useParams<{ id?: string }>();
  const inProject = !!id && id !== "new";
  return (
    <header className="topbar">
      <Link href="/" className={`topbar__brand${inProject ? " topbar__brand--wide" : ""}`}>
        <Mark />
        <div>Plan Review <span>Structural and geotechnical</span></div>
      </Link>
      <div className="topbar__spacer" />
      {inProject && <Suspense fallback={null}><ProjectSearch id={id} /></Suspense>}
      <User />
    </header>
  );
}

export default function TopBar() {
  return <Suspense fallback={<header className="topbar" />}><TopBarInner /></Suspense>;
}

/** The bar of the pages that belong to no county and need no login (staff login, password reset, invitations). */
export function BrandBar() {
  return (
    <header className="topbar">
      <Link href="/" className="topbar__brand">
        <Mark />
        <div>Plan Review <span>Structural and geotechnical</span></div>
      </Link>
    </header>
  );
}
