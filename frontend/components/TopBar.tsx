"use client";

import { Search } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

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
    </header>
  );
}

export default function TopBar() {
  return <Suspense fallback={<header className="topbar" />}><TopBarInner /></Suspense>;
}
