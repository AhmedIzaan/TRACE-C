"use client";

import { Add, ArrowRight } from "@/components/icons";
import Link from "next/link";
import { DashHead, Panel, Stats } from "@/components/Dash";
import JourneyStrip from "@/components/JourneyStrip";
import PermitList from "@/components/PermitList";
import { usePortal } from "@/components/PortalShell";
import { LoadError, Skeleton, Tag } from "@/components/ui";
import { api, STATE_WORD, type AppEvent, type ApplicationSummary } from "@/lib/api";
import { byAttention, eventWords, turnWords } from "@/lib/applicant";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { useApi } from "@/lib/useApi";
import ApplicationTable, { actionOf, groupOf, hrefOf, toneOf, type Group } from "./ApplicationTable";

const GROUPS: Group[] = ["you", "draft", "county", "closed"];

/** The applicant's dashboard in a county: how many are where, the one thing to do next, their applications, and what has happened. */
export default function PortalDashboard({ slug, userId }: { slug: string; userId: string }) {
  const mine = useApi(`my-applications:${userId}`, () => api.myApplications());
  const here = byAttention((mine.data ?? []).filter((a) => a.county.slug === slug));
  const count = (g: Group) => (mine.data ? here.filter((a) => groupOf(a) === g).length : undefined);
  const waiting = count("you") ?? 0;
  // The one to do next: the county is waiting on it, or else the newest draft.
  const next = here.find((a) => a.turn === "applicant");
  const others = here.filter((a) => a.id !== next?.id);
  const none = !!mine.data && here.length === 0;

  return (
    <div className="dash enter">
      <DashHead title={t("pnav.dashboard")}
        sub={mine.data && !none ? (waiting === 0 ? t("dash.sub.none") : waiting === 1 ? t("dash.sub.one") : t("dash.sub.many", { n: waiting })) : undefined}
        actions={!none && <Link href={`/${slug}/apply`} className={`btn ${next ? "btn--tertiary" : "btn--primary"}`}>{t("home.new")} <Add size={16} aria-hidden /></Link>} />
      {mine.error && !mine.data && <LoadError what={t("applications.error.what")} message={mine.error} onRetry={mine.reload} />}
      {!mine.data && !mine.error && <div className="dash__loading" aria-busy="true"><Skeleton h={96} /><Skeleton h={240} /></div>}

      {none && (
        <div className="dgrid">
          <div className="dgrid__main"><Panel title={t("home.first.title")}><PermitList slug={slug} level="h3" /></Panel></div>
          <div className="dgrid__side">
            <Panel title={t("how.title")}>
              <ol className="howlist">{([1, 2, 3, 4] as const).map((n) => <li key={n}><strong>{t(`how.${n}.title`)}</strong><span>{t(`how.${n}.text`)}</span></li>)}</ol>
            </Panel>
          </div>
        </div>
      )}

      {mine.data && !none && (
        <>
          <Stats label={t("dash.stats")} items={GROUPS.map((g) => ({ id: g, label: t(`dash.stat.${g}`), value: count(g), href: `/${slug}/applications?tab=${g}`, strong: g === "you" }))} />
          <div className="dgrid">
            <div className="dgrid__main">
              {next && <Next slug={slug} a={next} />}
              {others.length > 0 && (
                <Panel title={next ? t("dash.others") : t("dash.recent")} flush action={<Link href={`/${slug}/applications`} className="textlink">{t("dash.all")} <ArrowRight size={16} aria-hidden /></Link>}>
                  <ApplicationTable slug={slug} rows={others.slice(0, 5)} label={next ? t("dash.others") : t("dash.recent")} />
                </Panel>
              )}
            </div>
            <div className="dgrid__side">
              <Activity slug={slug} apps={here} />
              <Panel title={t("dash.start")}>
                <PermitList slug={slug} level="h3" compact />
              </Panel>
              <Contact />
            </div>
          </div>
        </>
      )}
    </div>
  );
}

/** Who to ask. The side menu carries this; a phone has no side menu, so the dashboard shows it there. */
function Contact() {
  const { county } = usePortal();
  const b = county.branding;
  if (!b.contact_email && !b.contact_phone) return null;
  return (
    <Panel title={t("signin.help")} className="panel--phone">
      <p className="contact">
        {b.contact_email && <a href={`mailto:${b.contact_email}`}>{b.contact_email}</a>}
        {b.contact_phone && <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a>}
      </p>
    </Panel>
  );
}

function Next({ slug, a }: { slug: string; a: ApplicationSummary }) {
  const asked = useApi(a.state === "corrections_sent" ? `comments:${a.id}` : null, () => api.applicationComments(slug, a.id));
  const n = asked.data?.length ?? 0;
  return (
    <section className="nextstep nextstep--you nextup" aria-labelledby="nextup-title">
      <div className="nextup__top">
        <div className="nextup__words">
          <h2 id="nextup-title" className="nextup__title">{a.name}</h2>
          <p className="nextup__say"><Tag tone={toneOf(a)}>{STATE_WORD[a.state]}</Tag> <span>{turnWords(a.state, a.turn)}{n > 0 ? ` ${n === 1 ? t("dash.comments.one") : t("dash.comments.many", { n })}` : ""}</span></p>
        </div>
        <Link href={hrefOf(slug, a)} className="btn btn--primary">{actionOf(a)} <ArrowRight size={16} aria-hidden /></Link>
      </div>
      <JourneyStrip state={a.state} turn={a.turn} />
    </section>
  );
}

/** The newest events of the applications that have been sent (a draft's saves are not news). */
function Activity({ slug, apps }: { slug: string; apps: ApplicationSummary[] }) {
  const watched = apps.filter((a) => a.state !== "draft").sort((x, y) => ((y.updated_at ?? y.created_at) > (x.updated_at ?? x.created_at) ? 1 : -1)).slice(0, 4);
  const key = watched.map((a) => `${a.id}:${a.updated_at ?? ""}`).join(",");
  const feed = useApi(key ? `portal-activity:${key}` : null, async () => {
    const lists = await Promise.all(watched.map(async (a) => (await api.applicationHistory(slug, a.id)).map((e) => ({ e, a }))));
    // Newest first; events that follow each other on one application share its name.
    return lists.flat().sort((x, y) => (y.e.at > x.e.at ? 1 : -1)).slice(0, 6).reduce<{ a: ApplicationSummary; events: AppEvent[] }[]>((groups, { e, a }) => {
      const last = groups[groups.length - 1];
      if (last && last.a.id === a.id) last.events.push(e); else groups.push({ a, events: [e] });
      return groups;
    }, []);
  });
  return (
    <Panel title={t("dash.activity")}>
      {!key ? <p className="helper">{t("dash.activity.none")}</p>
        : feed.error && !feed.data ? <LoadError what={t("app.what.activity")} message={feed.error} onRetry={feed.reload} />
        : !feed.data ? <Skeleton h={160} />
        : (
          <ol className="feed">
            {feed.data.map(({ a, events }) => (
              <li key={events[0].id}>
                <h3 className="feed__where"><Link href={hrefOf(slug, a)}>{a.name}</Link></h3>
                <ol>
                  {events.map((e) => (
                    <li key={e.id}>
                      <span className="feed__what">{eventWords(e, (k) => k.replace(/_/g, " "))}</span>
                      <span className="feed__when">{fmtDateTime(e.at)}</span>
                    </li>
                  ))}
                </ol>
              </li>
            ))}
          </ol>
        )}
    </Panel>
  );
}
