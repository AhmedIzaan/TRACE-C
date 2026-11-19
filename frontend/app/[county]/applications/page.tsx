"use client";

import { ArrowLeft, ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import JourneyStrip from "@/components/JourneyStrip";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Skeleton, Tag } from "@/components/ui";
import { api, STATE_WORD } from "@/lib/api";
import { byAttention, turnWords } from "@/lib/applicant";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

/** The applicant's applications to this county (T3.7), newest first, each with its status and whose move it is. All text goes through `t` (T3.9). */
export default function Applications() {
  const { slug, county, me } = usePortal();
  const mine = useApi(me ? `my-applications:${me.id}` : null, () => api.myApplications());
  const here = byAttention((mine.data ?? []).filter((a) => a.county.slug === slug));
  return (
    <div className="portal portal--narrow enter">
      <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>
      <h1 className="page-title">{t("applications.title")}</h1>
      {me === null && <Empty scene="sheets" title={t("applications.login")} action={<Link className="btn btn--primary" href={`/${slug}/login`}>{t("applications.login.button")}</Link>} />}
      {mine.error && !mine.data && <LoadError what={t("applications.error.what")} message={mine.error} onRetry={mine.reload} />}
      {me && mine.loading && !mine.data && <Skeleton h={120} style={{ marginTop: 24 }} />}
      {mine.data && here.length === 0 && <Empty title={t("applications.empty.title")} action={<Link className="btn btn--primary" href={`/${slug}`}>{t("applications.empty.button")}</Link>}>{t("applications.empty.text")}</Empty>}
      <ul className="applist" style={{ marginTop: 24 }}>
        {here.map((a) => (
          <li key={a.id} className="applist__item">
            <div className="applist__text">
              <span className="applist__name">{a.name}</span>
              <span className="applist__meta">{t("applications.meta", { record: a.record_number ? `${a.record_number} · ` : "", when: a.state === "draft" ? t("applications.last_saved") : t("applications.updated"), time: fmtDateTime(a.updated_at ?? a.created_at) })}</span>
              <span className="applist__meta">{turnWords(a.state, a.turn)}</span>
              <JourneyStrip state={a.state} turn={a.turn} compact />
            </div>
            <Tag tone={a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : "blue"}>{STATE_WORD[a.state]}</Tag>
            <Link href={a.state === "draft" ? `/${slug}/applications/${a.id}/edit` : `/${slug}/applications/${a.id}`} className="btn btn--tertiary">
              {a.state === "draft" ? t("applications.continue") : t("applications.open")} <ArrowRight size={16} aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
