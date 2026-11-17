"use client";

import { ArrowLeft, ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Skeleton, Tag } from "@/components/ui";
import { api, STATE_WORD } from "@/lib/api";
import { turnWords } from "@/lib/applicant";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/useApi";

/** The applicant's applications to this county (T3.7), newest first, each with its status and whose move it is. */
export default function Applications() {
  const { slug, county, me } = usePortal();
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const here = (mine.data ?? []).filter((a) => a.county.slug === slug);
  return (
    <div className="portal portal--narrow enter">
      <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>
      <h1 className="page-title">Your applications</h1>
      {me === null && <Empty title="Log in to see your applications" action={<Link className="btn btn--primary" href={`/${slug}/login`}>Log in</Link>} />}
      {mine.error && !mine.data && <LoadError what="your applications" message={mine.error} onRetry={mine.reload} />}
      {me && mine.loading && !mine.data && <Skeleton h={120} style={{ marginTop: 24 }} />}
      {mine.data && here.length === 0 && <Empty title="No applications yet" action={<Link className="btn btn--primary" href={`/${slug}`}>See permit types</Link>}>Start one from the county&apos;s page.</Empty>}
      <ul className="applist" style={{ marginTop: 24 }}>
        {here.map((a) => (
          <li key={a.id} className="applist__item">
            <div className="applist__text">
              <span className="applist__name">{a.name}</span>
              <span className="applist__meta">{a.record_number ? `${a.record_number} · ` : ""}{a.state === "draft" ? "last saved" : "updated"} {fmtDateTime(a.updated_at ?? a.created_at)}</span>
              <span className="applist__meta">{turnWords(a.state, a.turn)}</span>
            </div>
            <Tag tone={a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : "blue"}>{STATE_WORD[a.state]}</Tag>
            <Link href={a.state === "draft" ? `/${slug}/applications/${a.id}/edit` : `/${slug}/applications/${a.id}`} className="btn btn--tertiary">
              {a.state === "draft" ? "Continue" : "Open"} <ArrowRight size={16} aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
