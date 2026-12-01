"use client";

import { Add, ArrowRight } from "@/components/icons";
import Link from "next/link";
import JourneyStrip from "@/components/JourneyStrip";
import PermitList from "@/components/PermitList";
import { LoadError, Skeleton, Tag } from "@/components/ui";
import { api, STATE_WORD, type ApplicationSummary } from "@/lib/api";
import { byAttention, turnWords } from "@/lib/applicant";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";

const action = (a: ApplicationSummary) =>
  a.state === "draft" ? t("applications.continue") : a.state === "corrections_sent" ? t("home.act.corrections") : a.state === "returned" ? t("home.act.returned") : a.state === "approved" ? t("home.act.approved") : t("home.act.view");

/** A signed-in applicant's home in this county: what needs them first, then what the county has, then what is closed. Each row says its state and offers the one next thing to do. */
export default function MyApplications({ slug, userId }: { slug: string; userId: string }) {
  const mine = useApi(`my-applications:${userId}`, () => api.myApplications());
  const here = byAttention((mine.data ?? []).filter((a) => a.county.slug === slug));
  const groups = [
    { id: "you", title: t("home.group.you"), rows: here.filter((a) => a.turn === "applicant") },
    { id: "county", title: t("home.group.county"), rows: here.filter((a) => a.turn === "county") },
    { id: "closed", title: t("home.group.closed"), rows: here.filter((a) => a.turn === "none") },
  ].filter((g) => g.rows.length > 0);
  const first = groups[0]?.id === "you" ? groups[0].rows[0].id : null;
  const none = !!mine.data && here.length === 0;

  return (
    <div className="enter">
      <header className="band">
        <div className="band__in homehead">
          <h1 className="band__title">{t("applications.title")}</h1>
          {!none && <Link href={`/${slug}/apply`} className={`btn ${first ? "btn--tertiary" : "btn--primary"}`}>{t("home.new")} <Add size={16} aria-hidden /></Link>}
        </div>
      </header>
      <div className="portal portal--home">
      {mine.error && !mine.data && <LoadError what={t("applications.error.what")} message={mine.error} onRetry={mine.reload} />}
      {!mine.data && !mine.error && <div style={{ display: "grid", gap: 12 }} aria-busy="true"><Skeleton h={88} /><Skeleton h={88} /></div>}
      {none && (
        <section aria-labelledby="first-title" className="homesec">
          <h2 id="first-title" className="section__title">{t("home.first.title")}</h2>
          <PermitList slug={slug} level="h3" />
        </section>
      )}
      {groups.map((g) => (
        <section key={g.id} aria-labelledby={`g-${g.id}`} className="homesec">
          <h2 id={`g-${g.id}`} className="section__title">{g.title} <span className="homesec__n">{g.rows.length}</span></h2>
          <ul className="myapps">
            {g.rows.map((a) => {
              const href = a.state === "draft" ? `/${slug}/applications/${a.id}/edit` : `/${slug}/applications/${a.id}`;
              return (
                <li key={a.id} className="myapps__item">
                  <div className="myapps__text">
                    <h3 className="myapps__name"><Link href={href}>{a.name}</Link></h3>
                    <p className="myapps__meta">{[a.permit_type, a.record_number, `${a.state === "draft" ? t("applications.last_saved") : t("applications.updated")} ${fmtDateTime(a.updated_at ?? a.created_at)}`].filter(Boolean).join(" · ")}</p>
                    <p className="myapps__state"><Tag tone={a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : a.turn === "none" ? "gray" : "blue"}>{STATE_WORD[a.state]}</Tag> <span>{turnWords(a.state, a.turn)}</span></p>
                  </div>
                  <div className="myapps__journey"><JourneyStrip state={a.state} turn={a.turn} compact /></div>
                  <Link href={href} className={`btn ${a.id === first ? "btn--primary" : "btn--tertiary"} myapps__act`} aria-label={`${action(a)}: ${a.name}`}>{action(a)} <ArrowRight size={16} aria-hidden /></Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      </div>
    </div>
  );
}
