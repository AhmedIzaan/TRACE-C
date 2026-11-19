"use client";

import { ArrowDown, ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import Illustration from "@/components/brand/Illustration";
import { CountyBadge } from "@/components/brand/Mark";
import JourneyStrip from "@/components/JourneyStrip";
import Needs from "@/components/Needs";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Skeleton, Tag } from "@/components/ui";
import { byAttention } from "@/lib/applicant";
import { api, STATE_WORD } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

/** A county's public page (T3.1): who it is, how to reach it, and the permits it takes with what each one needs. No login to browse. The hero says whose page this is and what to do; the
 * drawing beside it is the product's idea (a finding traced to a box on a sheet), drawn once as the page arrives. */
export default function County() {
  const { slug, county, me } = usePortal();
  const types = useApi(`public-types:${slug}`, () => api.publicPermitTypes(slug));
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const here = byAttention((mine.data ?? []).filter((a) => a.county.slug === slug));
  const b = county.branding;
  const name = b.display_name || county.name;
  const contact = [
    b.contact_email && { label: t("county.contact.email"), value: <a href={`mailto:${b.contact_email}`}>{b.contact_email}</a> },
    b.contact_phone && { label: t("county.contact.phone"), value: <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a> },
    b.address && { label: t("county.contact.address"), value: b.address },
  ].filter(Boolean) as { label: string; value: React.ReactNode }[];

  return (
    <div className="portal portal--wide">
      <header className="hero">
        <div className="hero__text">
          <CountyBadge name={name} src={b.logo ? api.publicLogoUrl(slug, b.logo) : null} size={56} />
          <h1 className="hero__title">{name}</h1>
          <p className="hero__lead">{t("county.intro")}</p>
          <div className="hero__actions">
            <a href="#types" className="btn btn--primary">{t("county.cta")} <ArrowDown size={16} aria-hidden /></a>
            {me
              ? <Link href={`/${slug}/applications`} className="btn btn--tertiary">{t("applications.title")} <ArrowRight size={16} aria-hidden /></Link>
              : <Link href={`/${slug}/login`} className="btn btn--tertiary">{t("county.have_account")} <ArrowRight size={16} aria-hidden /></Link>}
          </div>
          {contact.length > 0 && (
            <dl className="portal__contact" aria-label={t("county.contact.label")}>
              {contact.map((c) => <div key={c.label}><dt>{c.label}</dt><dd>{c.value}</dd></div>)}
            </dl>
          )}
        </div>
        <div className="hero__art" aria-hidden><Illustration scene="trace" animate /></div>
      </header>

      {here.length > 0 && (
        <section aria-labelledby="mine-title">
          <h2 id="mine-title" className="section__title">{t("applications.title")}</h2>
          <ul className="applist" style={{ marginTop: 16 }}>
            {here.map((a) => (
              <li key={a.id} className="applist__item">
                <div className="applist__text">
                  <span className="applist__name">{a.name}</span>
                  <span className="applist__meta">{a.permit_type}{a.record_number ? ` · ${a.record_number}` : ""} · {a.state === "draft" ? t("applications.last_saved") : t("applications.updated")} {fmtDateTime(a.updated_at ?? a.created_at)}</span>
                  <JourneyStrip state={a.state} turn={a.turn} compact />
                </div>
                {a.state === "draft"
                  ? <Link href={`/${slug}/applications/${a.id}/edit`} className="btn btn--tertiary">{t("applications.continue")} <ArrowRight size={16} aria-hidden /></Link>
                  : <><Tag tone={a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : "blue"}>{STATE_WORD[a.state]}</Tag>
                      <Link href={`/${slug}/applications/${a.id}`} className="btn btn--tertiary">{t("applications.open")} <ArrowRight size={16} aria-hidden /></Link></>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section id="types" aria-labelledby="types-title">
        <h2 id="types-title" className="section__title">{t("county.types.title")}</h2>
        {types.error && !types.data && <LoadError what={t("county.types.what")} message={types.error} onRetry={types.reload} />}
        {types.loading && !types.data && <div style={{ display: "grid", gap: 12, marginTop: 24 }}><Skeleton h={24} w="40%" /><Skeleton h={14} w="70%" /><Skeleton h={120} /></div>}
        {types.data && types.data.length === 0 && <Empty scene="sheets" title={t("county.types.empty.title")}>{t("county.types.empty.text")}</Empty>}
        {types.data?.map((pt) => {
          const required = pt.slots.filter((s) => s.requirement === "required").length;
          return (
            <article key={pt.key} className="ptype" aria-labelledby={`pt-${pt.key}`}>
              <div className="ptype__intro">
                <h3 id={`pt-${pt.key}`} className="ptype__name">{pt.name}</h3>
                {pt.description && <p className="ptype__desc">{pt.description}</p>}
                {pt.sections.length > 0 && <p className="helper">{t("county.type.sections", { list: pt.sections.join(", ") })}</p>}
                <p className="ptype__count">{t("county.type.count", { n: pt.slots.length, required })}</p>
                <Link href={`/${slug}/apply/${pt.key}`} className="btn btn--primary ptype__start">{t("county.type.start")} <ArrowRight size={16} aria-hidden /></Link>
              </div>
              <div className="ptype__needs">
                <h4 className="ptype__needs-title">{t("county.type.needs")}</h4>
                <Needs slots={pt.slots} />
              </div>
            </article>
          );
        })}
      </section>
    </div>
  );
}
