"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import JourneyStrip from "@/components/JourneyStrip";
import { Tag } from "@/components/ui";
import { STATE_WORD, type ApplicationSummary } from "@/lib/api";
import { turnWords } from "@/lib/applicant";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";

/** Which of the four lists an application is in: waiting for the applicant, still a draft, with the county, or closed. */
export type Group = "you" | "draft" | "county" | "closed";
export const groupOf = (a: ApplicationSummary): Group => (a.state === "draft" ? "draft" : a.turn === "applicant" ? "you" : a.turn === "county" ? "county" : "closed");
export const hrefOf = (slug: string, a: ApplicationSummary) => (a.state === "draft" ? `/${slug}/applications/${a.id}/edit` : `/${slug}/applications/${a.id}`);
export const actionOf = (a: ApplicationSummary) =>
  a.state === "draft" ? t("applications.continue") : a.state === "corrections_sent" ? t("home.act.corrections") : a.state === "returned" ? t("home.act.returned") : a.state === "approved" ? t("home.act.approved") : t("home.act.view");
export const toneOf = (a: ApplicationSummary) => (a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : a.turn === "none" ? "gray" : "blue");

/** Applications as rows: what it is, where it stands, how far along, and the one thing to do. On a phone each row stacks. */
export default function ApplicationTable({ slug, rows, label }: { slug: string; rows: ApplicationSummary[]; label: string }) {
  return (
    <table className="apptable" aria-label={label}>
      <thead>
        <tr>
          <th scope="col">{t("apps.col.name")}</th>
          <th scope="col">{t("apps.col.status")}</th>
          <th scope="col" className="apptable__progress">{t("apps.col.progress")}</th>
          <th scope="col" className="apptable__when">{t("apps.col.updated")}</th>
          <th scope="col"><span className="sr-only">{t("apps.col.action")}</span></th>
        </tr>
      </thead>
      <tbody>
        {rows.map((a) => (
          <tr key={a.id}>
            <th scope="row">
              <Link href={hrefOf(slug, a)} className="apptable__name">{a.name}</Link>
              <span className="apptable__meta">{[a.permit_type, a.record_number].filter(Boolean).join(" · ")}</span>
            </th>
            <td><Tag tone={toneOf(a)}>{STATE_WORD[a.state]}</Tag><span className="apptable__meta">{turnWords(a.state, a.turn)}</span></td>
            <td className="apptable__progress"><JourneyStrip state={a.state} turn={a.turn} compact /></td>
            <td className="apptable__when">{fmtDateTime(a.updated_at ?? a.created_at)}</td>
            <td className="apptable__act">
              <Link href={hrefOf(slug, a)} className={`btn btn--sm ${groupOf(a) === "you" ? "btn--primary" : "btn--tertiary"}`} aria-label={`${actionOf(a)}: ${a.name}`}>{actionOf(a)} <ArrowRight size={16} aria-hidden /></Link>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
