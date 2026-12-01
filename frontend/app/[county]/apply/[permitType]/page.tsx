"use client";

import { ArrowLeft, ArrowRight } from "@/components/icons";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { DashHead } from "@/components/Dash";
import Needs from "@/components/Needs";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Notice, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

const GROUPS = ["required", "conditional", "optional"] as const;

/** One permit's page (T3.1-T3.3), open to anyone: what it is, the documents grouped by whether they are always, sometimes or never needed, and Start. Signing in is asked only on Start.
 * A person with drafts of this permit is offered to continue one first, so a second click does not make a second draft. */
export default function Permit() {
  const { permitType } = useParams<{ permitType: string }>();
  const { slug, county, me } = usePortal();
  const router = useRouter();
  const type = useApi(`public-type:${slug}:${permitType}`, () => api.publicPermitType(slug, permitType));
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const [starting, setStarting] = useState(false);
  const [failed, setFailed] = useState("");
  const here = `/${slug}/apply/${permitType}`;
  const drafts = (mine.data ?? []).filter((a) => a.state === "draft" && a.county.slug === slug && a.permit_type === type.data?.name);
  const back = <Link href={me ? `/${slug}/apply` : `/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {me ? t("permits.all") : county.branding.display_name || county.name}</Link>;

  async function start() {
    setStarting(true);
    setFailed("");
    try {
      const draft = await api.startApplication(slug, permitType);
      router.push(`/${slug}/applications/${draft.id}/edit`);
    } catch (e) {
      setFailed((e as Error).message);
      setStarting(false);
    }
  }

  if (!type.data) {
    const closed = /not found/i.test(type.error ?? "");
    return (
      <div className="portal portal--home">
        {back}
        {closed ? <Empty scene="error" title={t("apply.closed.title")}>{t("apply.closed.text")}</Empty>
          : type.error ? <LoadError what={t("apply.what.type")} message={type.error} onRetry={type.reload} />
          : <div style={{ display: "grid", gap: 12 }} aria-busy="true"><Skeleton w="50%" h={40} /><Skeleton h={200} /></div>}
      </div>
    );
  }
  const p = type.data;
  const waiting = me === undefined || (!!me && !mine.data && !mine.error);
  return (
    <div className={me ? "dash enter" : "enter"}>
      {me ? <DashHead back={back} title={p.name} sub={p.description || undefined} /> : (
        <header className="band band--lift">
          <div className="band__in">
            {back}
            <h1 className="band__title">{p.name}</h1>
            {p.description && <p className="band__lead">{p.description}</p>}
          </div>
        </header>
      )}
      <div className={me ? "" : "portal portal--home"}>
      <div className="permit">
        <div className="permit__main">
          <section aria-labelledby="needs-title" className="homesec">
            <h2 id="needs-title" className="countyhome__h">{t("county.type.needs")}</h2>
            {GROUPS.map((g) => {
              const slots = p.slots.filter((s) => s.requirement === g);
              if (!slots.length) return null;
              return (
                <div key={g} className="permit__group">
                  <h3 className="permit__group-title">{t(`permit.group.${g}`)}</h3>
                  <Needs slots={slots} tags={false} />
                </div>
              );
            })}
            <p className="helper">{t("permit.pdf")}</p>
          </section>
        </div>
        <aside className="permit__start" aria-label={t("permit.start.label")}>
          {failed && <Notice tone="red" title={t("apply.failed")}>{failed}</Notice>}
          {waiting ? <Skeleton h={48} /> : drafts.length > 0 ? (
            <>
              <h2 className="permit__start-title">{drafts.length === 1 ? t("apply.drafts.one") : t("apply.drafts.many")}</h2>
              <ul className="permit__drafts">
                {drafts.map((d, i) => (
                  <li key={d.id}>
                    <span className="applist__name">{d.name}</span>
                    <span className="helper">{t("apply.last_saved", { when: fmtDateTime(d.updated_at ?? d.created_at) })}</span>
                    <Link href={`/${slug}/applications/${d.id}/edit`} className={`btn ${i === 0 ? "btn--primary" : "btn--tertiary"} signin__wide`}>{t("applications.continue")} <ArrowRight size={16} aria-hidden /></Link>
                  </li>
                ))}
              </ul>
              <button type="button" className="btn btn--tertiary signin__wide" onClick={start} disabled={starting}>{starting ? t("apply.starting") : t("apply.new")}</button>
            </>
          ) : (
            <>
              {me ? (
                <button type="button" className="btn btn--primary signin__wide" onClick={start} disabled={starting}>{starting ? t("apply.starting") : t("county.type.start")} <ArrowRight size={16} aria-hidden /></button>
              ) : (
                <Link href={`/${slug}/login?next=${encodeURIComponent(here)}`} className="btn btn--primary signin__wide">{t("county.type.start")} <ArrowRight size={16} aria-hidden /></Link>
              )}
              <p className="helper">{me ? t("permit.start.saved") : t("permit.start.login")}</p>
            </>
          )}
          {p.sections.length > 0 && (
            <div className="permit__asks">
              <h2 className="permit__asks-title">{t("permit.asks")}</h2>
              <ul>{p.sections.map((s) => <li key={s}>{s}</li>)}</ul>
            </div>
          )}
        </aside>
      </div>
      </div>
    </div>
  );
}
