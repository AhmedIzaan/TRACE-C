"use client";

import { usePathname } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { CountyProvider, NO_COUNTY_PAGES, useCounty } from "@/lib/county";
import { LoadError, Notice, PageHead, TableSkeleton } from "./ui";
import StaffNav from "./StaffNav";
import TopBar from "./TopBar";

/** Holds the page back until the workspace knows its county (every request names it), and says so when the account has no staff role anywhere. */
function Gate({ children }: { children: ReactNode }) {
  const { loading, error, active } = useCounty();
  const pathname = usePathname();
  if (NO_COUNTY_PAGES.includes(pathname)) return children;
  if (loading) return <div className="page"><TableSkeleton rows={3} cols={3} /></div>;
  if (error) return <div className="page"><LoadError what="your counties" message={error} onRetry={() => window.location.reload()} /></div>;
  if (!active) {
    return (
      <div className="page" style={{ maxWidth: 720, margin: "0 auto" }}>
        <PageHead title="No staff access" />
        <Notice tone="blue" title="This account has no role in any county's review workspace.">
          If you are applying for a permit, open the county&apos;s permit page (the address your county gave you). If you should be on a county&apos;s staff,
          ask its admin for an invitation.
        </Notice>
      </div>
    );
  }
  return children;
}

/** The side menu, narrowed to icons inside a project; none on the second-step page, which comes before the workspace opens. */
function Side() {
  const path = usePathname();
  if (path === "/mfa") return null;
  return <StaffNav rail={/^\/projects\/(?!new)[^/]+/.test(path)} />;
}

/** The staff workspace's frame: top bar with the county, the side menu, and the page (T3.1). */
export default function StaffShell({ children }: { children: ReactNode }) {
  return (
    <CountyProvider>
      <TopBar />
      <div className="staff">
        <Suspense fallback={null}><Side /></Suspense>
        <main className="app-body" id="main" tabIndex={-1}><Suspense fallback={<div className="page"><TableSkeleton rows={3} cols={3} /></div>}><Gate>{children}</Gate></Suspense></main>
      </div>
    </CountyProvider>
  );
}
