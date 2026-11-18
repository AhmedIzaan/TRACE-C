"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import Needs from "@/components/Needs";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Skeleton, Tag } from "@/components/ui";
import { api, STATE_WORD } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

/** A county's public page (T3.1): who it is, how to reach it, and the permits it takes with what each one needs. No login to browse. */
export default function County() {
  const { slug, county, me } = usePortal();
  const types = useApi(`public-types:${slug}`, () => api.publicPermitTypes(slug));
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const here = (mine.data ?? []).filter((a) => a.county.slug === slug);
  const b = county.branding;
  const contact = [
    b.contact_email && { label: t("county.contact.email"), value: <a href={`mailto:${b.contact_email}`}>{b.contact_email}</a> },
    b.contact_phone && { label: t("county.contact.phone"), value: <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a> },
    b.address && { label: t("county.contact.address"), value: b.address },
  ].filter(Boolean) as { label: string; value: React.ReactNode }[];

  return (
    <div className="portal enter">
      <header className="portal__head">
        <h1 className="page-title">{b.display_name || county.name}</h1>
        <p className="page-sub">{t("county.intro")}</p>
        {contact.length > 0 && (
          <dl className="portal__contact" aria-label={t("county.contact.label")}>
            {contact.map((c) => <div key={c.label}><dt>{c.label}</dt><dd>{c.value}</dd></div>)}
          </dl>
        )}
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

      <section aria-labelledby="types-title">
        <h2 id="types-title" className="section__title">{t("county.types.title")}</h2>
        {types.error && !types.data && <LoadError what={t("county.types.what")} message={types.error} onRetry={types.reload} />}
        {types.loading && !types.data && <div style={{ display: "grid", gap: 12, marginTop: 24 }}><Skeleton h={24} w="40%" /><Skeleton h={14} w="70%" /><Skeleton h={120} /></div>}
        {types.data && types.data.length === 0 && <Empty title={t("county.types.empty.title")}>{t("county.types.empty.text")}</Empty>}
        {types.data?.map((pt) => (
          <article key={pt.key} className="ptype" aria-labelledby={`pt-${pt.key}`}>
            <div className="ptype__intro">
              <h3 id={`pt-${pt.key}`} className="ptype__name">{pt.name}</h3>
              {pt.description && <p className="ptype__desc">{pt.description}</p>}
              {pt.sections.length > 0 && <p className="helper">{t("county.type.sections", { list: pt.sections.join(", ") })}</p>}
              <Link href={`/${slug}/apply/${pt.key}`} className="btn btn--primary ptype__start">{t("county.type.start")} <ArrowRight size={16} aria-hidden /></Link>
            </div>
            <div className="ptype__needs">
              <h4 className="ptype__needs-title">{t("county.type.needs")}</h4>
              <Needs slots={pt.slots} />
            </div>
          </article>
        ))}
      </section>
    </div>
  );
}
