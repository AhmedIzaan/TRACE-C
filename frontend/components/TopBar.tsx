"use client";

import { Building, Document, Logout, Search, UserMultiple } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api, AUTH_PATHS } from "@/lib/api";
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
    <form className="topbar__search" role="search" onSubmit={(e) => {
      e.preventDefault();
      if (q.trim()) router.push(`/projects/${id}/search?q=${encodeURIComponent(q.trim())}`);
    }}>
      <Search size={16} aria-hidden />
      <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search every page (press /)" aria-label="Search every page of this project" />
    </form>
  );
}

/** Who is logged in, and the way out. The request also sends a visitor with no session to /login (api.ts). */
function User() {
  const me = useApi("me", api.me);
  const root = !!me.data?.is_platform_root;           // platform staff have no role in a county: no county request from here
  const access = useApi(me.data && !root ? "access" : null, api.access);        // a user with no role in the county gets an error here: no Members link
  const admin = !!access.data?.actions.includes("member.manage");
  const config = !!access.data?.actions.includes("config.read");
  async function logout() {
    await api.logout().catch(() => {});
    window.location.assign("/login");       // a full load: nothing of this user stays in memory
  }
  if (!me.data) return null;
  return (
    <div className="topbar__user">
      {root && <Link href="/platform" className="btn btn--ghost btn--sm">Platform <Building size={16} aria-hidden /></Link>}
      {config && <Link href="/settings/permit-types" className="btn btn--ghost btn--sm">Permit types <Document size={16} aria-hidden /></Link>}
      {admin && <Link href="/members" className="btn btn--ghost btn--sm">Members <UserMultiple size={16} aria-hidden /></Link>}
      <span title={me.data.email}>{me.data.name}</span>
      <button className="btn btn--ghost btn--sm" onClick={logout}>Log out <Logout size={16} aria-hidden /></button>
    </div>
  );
}

function TopBarInner() {
  const { id } = useParams<{ id?: string }>();
  const pathname = usePathname();
  const inProject = !!id && id !== "new";
  return (
    <header className="topbar">
      <Link href="/" className={`topbar__brand${inProject ? " topbar__brand--wide" : ""}`}>
        <Mark />
        <div>Plan Review <span>Structural and geotechnical</span></div>
      </Link>
      <div className="topbar__spacer" />
      {inProject && <Suspense fallback={null}><ProjectSearch id={id} /></Suspense>}
      {!AUTH_PATHS.includes(pathname) && <User />}
    </header>
  );
}

export default function TopBar() {
  return <Suspense fallback={<header className="topbar" />}><TopBarInner /></Suspense>;
}
