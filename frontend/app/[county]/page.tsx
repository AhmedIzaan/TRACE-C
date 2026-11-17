"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import Needs from "@/components/Needs";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Skeleton, Tag } from "@/components/ui";
import { api, STATE_WORD } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/useApi";

/** A county's public page (T3.1): who it is, how to reach it, and the permits it takes with what each one needs. No login to browse. */
export default function County() {
  const { slug, county, me } = usePortal();
  const types = useApi(`public-types:${slug}`, () => api.publicPermitTypes(slug));
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const here = (mine.data ?? []).filter((a) => a.county.slug === slug);
  const b = county.branding;
  const contact = [
    b.contact_email && { label: "Email", value: <a href={`mailto:${b.contact_email}`}>{b.contact_email}</a> },
    b.contact_phone && { label: "Phone", value: <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a> },
    b.address && { label: "Address", value: b.address },
  ].filter(Boolean) as { label: string; value: React.ReactNode }[];

  return (
    <div className="portal enter">
      <header className="portal__head">
        <h1 className="page-title">{b.display_name || county.name}</h1>
        <p className="page-sub">Apply for a building permit online. You can see what each permit needs without an account; you sign in when you start an application.</p>
        {contact.length > 0 && (
          <dl className="portal__contact" aria-label="Contact the county">
            {contact.map((c) => <div key={c.label}><dt>{c.label}</dt><dd>{c.value}</dd></div>)}
          </dl>
        )}
      </header>

      {here.length > 0 && (
        <section aria-labelledby="mine-title">
          <h2 id="mine-title" className="section__title">Your applications</h2>
          <ul className="applist" style={{ marginTop: 16 }}>
            {here.map((a) => (
              <li key={a.id} className="applist__item">
                <div className="applist__text">
                  <span className="applist__name">{a.name}</span>
                  <span className="applist__meta">{a.permit_type}{a.record_number ? ` · ${a.record_number}` : ""} · {a.state === "draft" ? "last saved" : "updated"} {fmtDateTime(a.updated_at ?? a.created_at)}</span>
                </div>
                {a.state === "draft"
                  ? <Link href={`/${slug}/applications/${a.id}/edit`} className="btn btn--tertiary">Continue <ArrowRight size={16} aria-hidden /></Link>
                  : <><Tag tone={a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : "blue"}>{STATE_WORD[a.state]}</Tag>
                      <Link href={`/${slug}/applications/${a.id}`} className="btn btn--tertiary">Open <ArrowRight size={16} aria-hidden /></Link></>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby="types-title">
        <h2 id="types-title" className="section__title">Permit types</h2>
        {types.error && !types.data && <LoadError what="the permit types" message={types.error} onRetry={types.reload} />}
        {types.loading && !types.data && <div style={{ display: "grid", gap: 12, marginTop: 24 }}><Skeleton h={24} w="40%" /><Skeleton h={14} w="70%" /><Skeleton h={120} /></div>}
        {types.data && types.data.length === 0 && <Empty title="No permits are open yet">Contact the county for how to apply.</Empty>}
        {types.data?.map((t) => (
          <article key={t.key} className="ptype" aria-labelledby={`pt-${t.key}`}>
            <div className="ptype__intro">
              <h3 id={`pt-${t.key}`} className="ptype__name">{t.name}</h3>
              {t.description && <p className="ptype__desc">{t.description}</p>}
              {t.sections.length > 0 && <p className="helper">The form asks about: {t.sections.join(", ")}.</p>}
              <Link href={`/${slug}/apply/${t.key}`} className="btn btn--primary ptype__start">Start application <ArrowRight size={16} aria-hidden /></Link>
            </div>
            <div className="ptype__needs">
              <h4 className="ptype__needs-title">What you&apos;ll need</h4>
              <Needs slots={t.slots} />
            </div>
          </article>
        ))}
      </section>
    </div>
  );
}
