"use client";

import { Add, Search } from "@/components/icons";
import Link from "next/link";
import { Suspense, useState } from "react";
import { DashHead } from "@/components/Dash";
import ApplicationTable, { groupOf, type Group } from "@/components/portal/ApplicationTable";
import { usePortal, useRequireLogin } from "@/components/PortalShell";
import { Empty, LoadError, Segmented, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { byAttention } from "@/lib/applicant";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";
import { useUrlTab } from "@/lib/useUrlTab";

const TABS = ["all", "you", "draft", "county", "closed"] as const;
type Tab = (typeof TABS)[number];

/** Every application of this person in this county, by list, with a filter. The list is in the address, so the dashboard's counts lead here. */
function List({ userId }: { userId: string }) {
  const { slug } = usePortal();
  const mine = useApi(`my-applications:${userId}`, () => api.myApplications());
  const [tab, setTab] = useUrlTab<Tab>(TABS);
  const [q, setQ] = useState("");
  const here = byAttention((mine.data ?? []).filter((a) => a.county.slug === slug));
  const count = (g: Group) => here.filter((a) => groupOf(a) === g).length;
  const needle = q.trim().toLowerCase();
  const rows = here.filter((a) => tab === "all" || groupOf(a) === tab).filter((a) => !needle || `${a.name} ${a.record_number ?? ""} ${a.permit_type ?? ""}`.toLowerCase().includes(needle));
  const none = !!mine.data && here.length === 0;

  return (
    <div className="dash enter">
      <DashHead title={t("pnav.applications")} actions={<Link href={`/${slug}/apply`} className="btn btn--primary">{t("home.new")} <Add size={16} aria-hidden /></Link>} />
      {mine.error && !mine.data && <LoadError what={t("applications.error.what")} message={mine.error} onRetry={mine.reload} />}
      {!mine.data && !mine.error && <div className="dash__loading" aria-busy="true"><Skeleton h={48} /><Skeleton h={280} /></div>}
      {none && <div className="panel panel--empty"><Empty scene="sheets" title={t("apps.empty.title")}>{t("apps.empty.text")}</Empty></div>}
      {mine.data && !none && (
        <>
          <div className="tools">
            <Segmented label={t("apps.filter")} value={tab} onChange={setTab} options={[
              { value: "all", label: t("apps.filter.all"), count: here.length }, { value: "you", label: t("dash.stat.you"), count: count("you") },
              { value: "draft", label: t("dash.stat.draft"), count: count("draft") }, { value: "county", label: t("dash.stat.county"), count: count("county") },
              { value: "closed", label: t("dash.stat.closed"), count: count("closed") }]} />
            <div className="input-wrap">
              <Search size={16} aria-hidden />
              <input className="input input--search" placeholder={t("apps.search")} aria-label={t("apps.search.label")} value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          </div>
          <div className="panel panel--flush">
            {rows.length ? <ApplicationTable slug={slug} rows={rows} label={t("pnav.applications")} />
              : <div className="panel--empty"><Empty scene="search" title={t("apps.none.title")}>{t("apps.none.text")}</Empty></div>}
          </div>
        </>
      )}
    </div>
  );
}

export default function Applications() {
  const me = useRequireLogin();
  const wait = <div className="dash" aria-busy="true"><Skeleton w="40%" h={32} /><Skeleton h={280} /></div>;
  if (!me) return wait;
  return <Suspense fallback={wait}><List userId={me.id} /></Suspense>;
}
