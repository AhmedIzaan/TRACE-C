"use client";

import { ArrowLeft } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { usePortal } from "@/components/PortalShell";
import SlotUploads from "@/components/SlotUploads";
import { Checkbox, Empty, LoadError, Notice, Skeleton, Tabs, Tag } from "@/components/ui";
import { api, STATE_WORD, type ApprovalInfo, type AppComment, type AppEvent, type ApplicantProgress, type Application } from "@/lib/api";
import { eventWords, turnWords } from "@/lib/applicant";
import { fmtBytes, fmtDateTime, plural } from "@/lib/format";
import { layout, resolve } from "@/lib/forms";
import { useLive } from "@/lib/live";
import { useApi } from "@/lib/useApi";

type Tab = "details" | "approved" | "respond" | "comments" | "files" | "activity";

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
  const approvedInfo = useApi<ApprovalInfo | null>(`approval:${id}`, () => api.applicationApproval(slug, id));
  const history = useApi<AppEvent[]>(tab === "activity" ? `history:${id}` : null, () => api.applicationHistory(slug, id));
  const a = app.data;
  // When the county has sent comments and it is the applicant's turn, open on them.
  const asked = a?.state === "corrections_sent" && (sentComments.data?.length ?? 0) > 0;
  const responding = a?.state === "corrections_sent" || a?.state === "returned";
  useEffect(() => { if (asked || a?.state === "returned") setTab("respond"); if (a?.state === "approved") setTab("approved"); }, [asked, a?.state]);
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
        { value: "details", label: "Details" }, ...(approvedInfo.data ? [{ value: "approved" as const, label: "Approved set" }] : []), ...(responding ? [{ value: "respond" as const, label: "Your response" }] : []), ...((sentComments.data?.length ?? 0) > 0 ? [{ value: "comments" as const, label: `Comments (${sentComments.data!.length})` }] : []),
        { value: "files", label: "Files" }, { value: "activity", label: "Activity" },
      ]} />
      <div role="tabpanel" className="apptab">
        {tab === "details" && <Details app={a} />}
        {tab === "approved" && approvedInfo.data && (
          <div className="respond">
            <p>The county approved this application on {approvedInfo.data.stamp.date}. These are your drawing sets with the county&apos;s stamp. Your own files are unchanged.</p>
            <ul className="applist">
              {approvedInfo.data.files.map((f) => (
                <li key={f.n} className="applist__item">
                  <div className="applist__text"><span className="applist__name">{f.name}</span><span className="applist__meta">{plural(f.pages, "page")} · {fmtBytes(f.size)}</span></div>
                  <a className="btn btn--tertiary btn--sm" href={api.applicationApprovalFileUrl(slug, id, f.n)} download>Download</a>
                </li>
              ))}
            </ul>
          </div>
        )}
        {tab === "respond" && responding && <Respond app={a} slug={slug} comments={sentComments.data ?? []} reload={() => { app.reload(); sentComments.reload(); }} />}
        {tab === "comments" && <Comments rows={sentComments.data ?? []} reportHref={(round) => api.applicationReportUrl(slug, id, round)} />}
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


function Comments({ rows, reportHref }: { rows: AppComment[]; reportHref: (round: number) => string }) {
  if (!rows.length) return <Empty title="No comments">The county has not sent any.</Empty>;
  const rounds = [...new Set(rows.map((r) => r.round))];
  return (
    <>
    <div className="form-actions" style={{ marginBottom: 16 }}>
      {rounds.map((n) => <a key={n} className="btn btn--tertiary btn--sm" href={reportHref(n)} download>Corrections report, round {n} (PDF)</a>)}
    </div>
    <ol className="timeline" aria-label="Comments from the county">
      {rows.map((c, i) => (
        <li key={i} className="timeline__item" style={{ flexDirection: "column", gap: 4 }}>
          <span className="timeline__what" style={{ whiteSpace: "pre-wrap" }}>{c.body}</span>
          <span className="applist__meta">{[c.where, c.code, c.quote ? `"${c.quote}"` : null].filter(Boolean).join(" · ")}{c.where || c.code || c.quote ? " · " : ""}sent {fmtDateTime(c.sent_at)}</span>
        </li>
      ))}
    </ol>
    </>
  );
}


/** The applicant's turn after the county's comments or a return (T7.2): start the corrections (a new version with the same files), answer each comment if
 *  they want, change the files, certify and send. */
function Respond({ app, slug, comments, reload }: { app: Application; slug: string; comments: AppComment[]; reload: () => void }) {
  const newest = app.versions[0];
  const started = newest?.status === "open";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [certify, setCertify] = useState(false);
  const [name, setName] = useState("");
  const saving = useRef<Set<Promise<unknown>>>(new Set());          // answers still being saved: sending waits for them
  const track = (p: Promise<unknown>) => { saving.current.add(p); p.finally(() => saving.current.delete(p)); };
  async function start() {
    setBusy(true); setError("");
    try { await api.startCorrections(slug, app.id); reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function send() {
    setBusy(true); setError("");
    try { await Promise.allSettled([...saving.current]); await api.resubmitApplication(slug, app.id, { certify, name: name.trim() }); reload(); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  if (!started) {
    return (
      <div className="respond">
        <p>{app.state === "returned" ? "The county returned your application. Make the changes it asks for, then send it again." : "The county has comments. Read them, make your changes and send the corrected set."}</p>
        <p className="helper">Your current files are copied into a new version that you can change. The version the county reviewed is kept as it was.</p>
        {error && <Notice tone="red" title="Could not start">{error}</Notice>}
        <div className="form-actions"><button className="btn btn--primary" disabled={busy} onClick={start}>Start my corrections</button></div>
      </div>
    );
  }
  return (
    <div className="respond">
      {comments.length > 0 && (
        <section aria-labelledby="rs-comments">
          <h3 id="rs-comments" className="review__title">The county&apos;s comments</h3>
          <p className="helper">You can answer each one. An answer is optional.</p>
          <ol className="respond__list">
            {comments.map((c) => <Answer key={c.id} c={c} slug={slug} appId={app.id} track={track} />)}
          </ol>
        </section>
      )}
      <section aria-labelledby="rs-files">
        <h3 id="rs-files" className="review__title">Your documents</h3>
        <p className="helper">Replace a file with the corrected one, or add a document. Files you do not change stay as they were.</p>
        <SlotUploads slug={slug} projectId={app.id} slots={app.slots} files={app.files} onChange={reload} />
      </section>
      <section aria-labelledby="rs-send">
        <h3 id="rs-send" className="review__title">Send the corrections</h3>
        <p className="helper">{app.statement}</p>
        <Checkbox label="I certify this" checked={certify} onChange={() => setCertify(!certify)} />
        <label className="field" style={{ maxWidth: 420, marginTop: 12 }}>
          <span className="field__label">Type your full name</span>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
        </label>
        {error && <Notice tone="red" title="Not sent">{error}</Notice>}
        <div className="form-actions"><button className="btn btn--primary" disabled={busy || !certify || !name.trim()} onClick={send}>Send corrections</button></div>
      </section>
    </div>
  );
}

function Answer({ c, slug, appId, track }: { c: AppComment; slug: string; appId: string; track: (p: Promise<unknown>) => void }) {
  const [text, setText] = useState(c.answer ?? "");
  const [state, setState] = useState<"" | "saving" | "saved" | "failed">("");
  async function save() {
    if (text.trim() === (c.answer ?? "")) return;
    setState("saving");
    const saving = api.answerComment(slug, appId, c.id, text);
    track(saving.catch(() => {}));
    try { await saving; setState("saved"); } catch { setState("failed"); }
  }
  return (
    <li className="respond__item">
      <p className="respond__said">{c.body}</p>
      <p className="applist__meta">{[c.where, c.code].filter(Boolean).join(" · ")}</p>
      <label className="field">
        <span className="field__label">Your answer (optional)</span>
        <textarea className="textarea" rows={3} maxLength={2000} value={text} onChange={(e) => { setText(e.target.value); setState(""); }} onBlur={save} />
      </label>
      <span className="helper" role="status">{state === "saving" ? "Saving…" : state === "saved" ? "Saved." : state === "failed" ? "Not saved. Try again." : ""}</span>
    </li>
  );
}
