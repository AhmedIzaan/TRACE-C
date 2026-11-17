"use client";

import { ArrowLeft } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Notice, Skeleton, Tabs, Tag } from "@/components/ui";
import { api, STATE_WORD, type AppComment, type AppEvent, type ApplicantProgress, type Application } from "@/lib/api";
import { eventWords, turnWords } from "@/lib/applicant";
import { fmtBytes, fmtDateTime, plural } from "@/lib/format";
import { layout, resolve } from "@/lib/forms";
import { useLive } from "@/lib/live";
import { useApi } from "@/lib/useApi";

type Tab = "details" | "comments" | "files" | "activity";

const show = (v: unknown): string => {
  if (v === true) return "Yes";
  if (v === false) return "No";
  if (Array.isArray(v)) return v.map(show).join(", ");
  if (v && typeof v === "object") return Object.values(v).map(show).join("; ");
  return String(v).replace(/_/g, " ");
};

/** One application, after it has been started (T3.7): where it is and whose turn, then Details, Files by version and Activity. A draft goes to the form. */
export default function ApplicationPage() {
  const { id } = useParams<{ id: string }>();
  const { slug, county } = usePortal();
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("details");
  const app = useApi<Application>(`application:${id}`, () => api.application(slug, id));
  const sentComments = useApi<AppComment[]>(`comments:${id}`, () => api.applicationComments(slug, id));
  const history = useApi<AppEvent[]>(tab === "activity" ? `history:${id}` : null, () => api.applicationHistory(slug, id));
  const a = app.data;
  // When the county has sent comments and it is the applicant's turn, open on them.
  const asked = a?.state === "corrections_sent" && (sentComments.data?.length ?? 0) > 0;
  useEffect(() => { if (asked) setTab("comments"); }, [asked]);
  // While the system works on it (just submitted), the server tells us how far it is and when it moves on (T4.1).
  const [live, setLive] = useState<ApplicantProgress | null>(null);
  const working = a?.state === "submitted" || a?.state === "processing";
  const { reload } = app;
  useLive<ApplicantProgress>(working ? api.applicantProgressUrl(slug, id) : null, {
    onEvent: (p) => { setLive(p); if (p.state !== a?.state) reload(); }, onEnd: () => { reload(); }, onTick: () => { reload(); },
  });
  useEffect(() => { if (a?.state === "draft") router.replace(`/${slug}/applications/${id}/edit`); }, [a?.state, slug, id, router]);
  useEffect(() => { document.title = a ? `${a.record_number ?? a.name} · ${county.branding.display_name || county.name}` : "Application"; }, [a, county]);

  const back = <Link href={`/${slug}/applications`} className="portal__back"><ArrowLeft size={16} aria-hidden /> Your applications</Link>;
  if (app.error && !a) return <div className="portal portal--narrow enter">{back}<LoadError what="this application" message={app.error} onRetry={app.reload} /></div>;
  if (!a || a.state === "draft") return <div className="portal portal--narrow">{back}<Skeleton w="50%" h={32} /><Skeleton h={140} style={{ marginTop: 24 }} /></div>;

  const tone = a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : a.turn === "none" ? "gray" : "blue";
  return (
    <div className="portal portal--narrow enter">
      {back}
      <header className="apphead">
        <h1 className="page-title">{a.permit_type?.name ?? a.name}</h1>
        <p className="apphead__meta">
          {a.record_number && <span>Record number <strong>{a.record_number}</strong></span>}
          {a.record_number && a.submitted_at && " · "}
          {a.submitted_at && <span>Submitted {fmtDateTime(a.submitted_at)}</span>}
        </p>
        <div className="apphead__state"><Tag tone={tone}>{STATE_WORD[a.state]}</Tag><span className="helper">{turnWords(a.state, a.turn)}</span></div>
        {working && (
          <div className="apphead__live" aria-live="polite">
            {live?.failed
              ? <span className="helper">Something went wrong while checking your documents. Please contact the county and give them your record number.</span>
              : <>
                  <span className="helper">Checking your documents{live?.progress != null ? `: ${Math.round(live.progress * 100)}%` : "…"}</span>
                  <div className="progress" role="progressbar" aria-label="Checking your documents" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((live?.progress ?? 0) * 100)}>
                    <i style={{ transform: `scaleX(${live?.progress ?? 0})` }} />
                  </div>
                </>}
          </div>
        )}
      </header>

      {a.state === "returned" && (
        <Notice tone="yellow" title="The county returned your application">
          <p className="intake__said">{a.return_message ?? "Contact the county for what to fix."}</p>
        </Notice>
      )}

      <Tabs label="Application" value={tab} onChange={setTab} options={[
        { value: "details", label: "Details" }, ...((sentComments.data?.length ?? 0) > 0 ? [{ value: "comments" as const, label: `Comments (${sentComments.data!.length})` }] : []),
        { value: "files", label: "Files" }, { value: "activity", label: "Activity" },
      ]} />
      <div role="tabpanel" className="apptab">
        {tab === "details" && <Details app={a} />}
        {tab === "comments" && <Comments rows={sentComments.data ?? []} />}
        {tab === "files" && <Files app={a} />}
        {tab === "activity" && (
          history.error && !history.data ? <LoadError what="the activity" message={history.error} onRetry={history.reload} />
            : !history.data ? <Skeleton h={120} />
            : <Activity events={history.data} slotLabel={(k) => a.slots.find((s) => s.key === k)?.label ?? k} />
        )}
      </div>
    </div>
  );
}

function Details({ app }: { app: Application }) {
  const props = app.form.schema.properties;
  const { sections, visible } = useMemo(() => {
    let visible = app.answers;
    try { visible = resolve(app.form, app.answers).visible; } catch { /* show what was saved */ }
    return { sections: layout(app.form), visible };
  }, [app]);
  return (
    <div className="review">
      {sections.map((s, i) => {
        const rows = s.fields.filter((f) => visible[f] !== undefined);
        if (!rows.length) return null;
        return (
          <section key={i} className="review__section" aria-labelledby={`d-${i}`}>
            <h3 id={`d-${i}`} className="review__title">{s.title || "More details"}</h3>
            <dl className="review__list">{rows.map((f) => <div key={f}><dt>{props[f]?.title ?? f}</dt><dd>{show(visible[f])}</dd></div>)}</dl>
          </section>
        );
      })}
      <section className="review__section" aria-labelledby="d-cert">
        <h3 id="d-cert" className="review__title">Certification</h3>
        <p className="helper">{app.statement}</p>
      </section>
    </div>
  );
}

function Files({ app }: { app: Application }) {
  const label = (key: string) => app.slots.find((s) => s.key === key)?.label ?? key;
  const withFiles = app.versions.filter((v) => v.files.length);
  if (!withFiles.length) return <Empty title="No files">No documents were uploaded.</Empty>;
  return (
    <div className="review">
      {withFiles.map((v) => (
        <section key={v.number} className="review__section" aria-labelledby={`v-${v.number}`}>
          <h3 id={`v-${v.number}`} className="review__title">Version {v.number}{v.number === app.versions[0].number ? " (latest)" : ""}</h3>
          <p className="helper">{v.frozen_at ? `Sent ${fmtDateTime(v.frozen_at)}` : "Not sent yet"}</p>
          <ul className="applist">
            {v.files.map((f) => (
              <li key={f.id} className="applist__item">
                <div className="applist__text">
                  <span className="applist__name">{f.name}</span>
                  <span className="applist__meta">{label(f.slot)} · {fmtBytes(f.size)}{f.pages ? ` · ${plural(f.pages, "page")}` : ""}</span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Activity({ events, slotLabel }: { events: AppEvent[]; slotLabel: (key: string) => string }) {
  if (!events.length) return <Empty title="Nothing yet">Steps appear here as the application moves.</Empty>;
  const rows = [...events].reverse();
  return (
    <ol className="timeline" aria-label="Activity, newest first">
      {rows.map((e) => (
        <li key={e.id} className="timeline__item">
          <span className="timeline__what">{eventWords(e, slotLabel)}</span>
          <span className="timeline__when">{fmtDateTime(e.at)}</span>
        </li>
      ))}
    </ol>
  );
}


function Comments({ rows }: { rows: AppComment[] }) {
  if (!rows.length) return <Empty title="No comments">The county has not sent any.</Empty>;
  return (
    <ol className="timeline" aria-label="Comments from the county">
      {rows.map((c, i) => (
        <li key={i} className="timeline__item" style={{ flexDirection: "column", gap: 4 }}>
          <span className="timeline__what" style={{ whiteSpace: "pre-wrap" }}>{c.body}</span>
          <span className="applist__meta">{[c.where, c.code, c.quote ? `"${c.quote}"` : null].filter(Boolean).join(" · ")}{c.where || c.code || c.quote ? " · " : ""}sent {fmtDateTime(c.sent_at)}</span>
        </li>
      ))}
    </ol>
  );
}
