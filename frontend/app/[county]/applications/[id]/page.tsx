"use client";

import { ArrowLeft, ArrowRight } from "@/components/icons";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { DashHead } from "@/components/Dash";
import { usePortal } from "@/components/PortalShell";
import Illustration from "@/components/brand/Illustration";
import JourneyStrip from "@/components/JourneyStrip";
import SlotUploads from "@/components/SlotUploads";
import Modal from "@/components/Modal";
import { Checkbox, Empty, LoadError, Notice, Skeleton, Tabs, Tag } from "@/components/ui";
import { api, STATE_WORD, type ApprovalInfo, type AppComment, type AppEvent, type ApplicantProgress, type Application } from "@/lib/api";
import { eventWords, turnWords } from "@/lib/applicant";
import { fmtBytes, fmtDateTime, plural } from "@/lib/format";
import { layout, resolve } from "@/lib/forms";
import { t } from "@/lib/i18n";
import { useLive } from "@/lib/live";
import { useApi } from "@/lib/useApi";

type Tab = "details" | "approved" | "respond" | "comments" | "files" | "activity";

const show = (v: unknown): string => {
  if (v === true) return t("common.yes");
  if (v === false) return t("common.no");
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
  const [withdrawing, setWithdrawing] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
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
  useEffect(() => { document.title = a ? `${a.record_number ?? a.name} · ${county.branding.display_name || county.name}` : t("app.title.none"); }, [a, county]);

  const back = <Link href={`/${slug}/applications`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {t("pnav.applications")}</Link>;
  if (app.error && !a) return <div className="dash enter">{back}<LoadError what={t("app.what")} message={app.error} onRetry={app.reload} /></div>;
  if (!a || a.state === "draft") return <div className="dash">{back}<Skeleton w="50%" h={32} /><Skeleton h={140} style={{ marginTop: 24 }} /></div>;

  const tone = a.state === "approved" ? "green" : a.turn === "applicant" ? "yellow" : a.turn === "none" ? "gray" : "blue";
  const next = a.state === "corrections_sent" ? { label: t("home.act.corrections"), to: "respond" as const }
    : a.state === "returned" ? { label: t("home.act.returned"), to: "respond" as const }
    : a.state === "approved" && approvedInfo.data ? { label: t("app.next.approved"), to: "approved" as const } : null;
  const goTo = (to: Tab) => { setTab(to); requestAnimationFrame(() => panel.current?.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" })); };
  const b = county.branding;
  const files = a.versions[0]?.files.length ?? a.files.length;
  return (
    <div className="dash enter">
      <DashHead back={back} title={a.name}
        sub={[a.permit_type?.name, a.record_number, a.submitted_at ? t("app.submitted", { when: fmtDateTime(a.submitted_at) }) : null].filter(Boolean).join(" · ")} />

      <div className="appcols">
      <div className="appcols__main">
      <section className={`nextstep${a.turn === "applicant" ? " nextstep--you" : ""}`} aria-labelledby="next-state">
        <div className="nextstep__top">
          <div className="nextstep__words">
            <Tag tone={tone}>{STATE_WORD[a.state]}</Tag>
            <h2 id="next-state" className="nextstep__title">{turnWords(a.state, a.turn)}</h2>
          </div>
          {next && tab !== next.to && <button type="button" className="btn btn--primary" onClick={() => goTo(next.to)}>{next.label} <ArrowRight size={16} aria-hidden /></button>}
        </div>
        <JourneyStrip state={a.state} turn={a.turn} />
        {working && (
          <div className="apphead__live" aria-live="polite">
            {live?.failed
              ? <span className="helper">{t("app.live.failed")}</span>
              : <>
                  <span className="helper">{live?.progress != null ? t("app.live.percent", { n: Math.round(live.progress * 100) }) : t("app.live")}</span>
                  <div className="progress" role="progressbar" aria-label={t("app.live.label")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((live?.progress ?? 0) * 100)}>
                    <i style={{ transform: `scaleX(${live?.progress ?? 0})` }} />
                  </div>
                </>}
          </div>
        )}
        {["intake", "in_review", "corrections_sent", "returned"].includes(a.state) && (
          <p className="nextstep__more"><button type="button" className="textlink textlink--quiet" onClick={() => setWithdrawing(true)}>{t("app.withdraw.open")}</button></p>
        )}
        {a.state === "returned" && <p className="intake__said">{a.return_message ?? t("app.returned.default")}</p>}
      </section>

      {withdrawing && <WithdrawDialog slug={slug} id={id} onClose={() => setWithdrawing(false)} onDone={() => { setWithdrawing(false); app.reload(); }} />}
      <div className="panel apppanel" ref={panel}>
      <Tabs label={t("app.tabs")} value={tab} onChange={setTab} options={[
        { value: "details", label: t("app.tab.details") }, ...(approvedInfo.data ? [{ value: "approved" as const, label: t("app.tab.approved") }] : []), ...(responding ? [{ value: "respond" as const, label: t("app.tab.respond") }] : []), ...(!responding && (sentComments.data?.length ?? 0) > 0 ? [{ value: "comments" as const, label: t("app.tab.comments", { n: sentComments.data!.length }) }] : []),
        { value: "files", label: t("app.tab.files") }, { value: "activity", label: t("app.tab.activity") },
      ]} />
      <div role="tabpanel" className="apptab">
        {tab === "details" && <Details app={a} />}
        {tab === "approved" && approvedInfo.data && (
          <div className="respond">
            <div className="certificate">
              <Illustration scene="approved" width={132} />
              <div className="certificate__body">
                <h2 className="certificate__title">{t("app.approved.title")}</h2>
                <p>{t("app.approved.text", { date: approvedInfo.data.stamp.date })}</p>
                <dl className="certificate__facts">
                  {a.record_number && <div><dt>{t("app.record")}</dt><dd className="mono">{a.record_number}</dd></div>}
                  <div><dt>{t("app.approved.on")}</dt><dd>{approvedInfo.data.stamp.date}</dd></div>
                  <div><dt>{t("app.approved.sets")}</dt><dd>{approvedInfo.data.files.length}</dd></div>
                </dl>
              </div>
            </div>
            <ul className="applist">
              {approvedInfo.data.files.map((f) => (
                <li key={f.n} className="applist__item">
                  <div className="applist__text"><span className="applist__name">{f.name}</span><span className="applist__meta">{plural(f.pages, "page")} · {fmtBytes(f.size)}</span></div>
                  <a className="btn btn--tertiary btn--sm" href={api.applicationApprovalFileUrl(slug, id, f.n)} download>{t("app.download")}</a>
                </li>
              ))}
            </ul>
          </div>
        )}
        {tab === "respond" && responding && <Respond app={a} slug={slug} comments={sentComments.data ?? []} reload={() => { app.reload(); sentComments.reload(); }} />}
        {tab === "comments" && <Comments rows={sentComments.data ?? []} reportHref={(round) => api.applicationReportUrl(slug, id, round)} />}
        {tab === "files" && <Files app={a} />}
        {tab === "activity" && (
          history.error && !history.data ? <LoadError what={t("app.what.activity")} message={history.error} onRetry={history.reload} />
            : !history.data ? <Skeleton h={120} />
            : <Activity events={history.data} slotLabel={(k) => a.slots.find((s) => s.key === k)?.label ?? k} />
        )}
      </div>
      </div>
      </div>
      <aside className="appside" aria-label={t("app.side.label")}>
        <dl className="appside__facts">
          {a.permit_type && <div><dt>{t("app.side.permit")}</dt><dd>{a.permit_type.name}</dd></div>}
          {a.record_number && <div><dt>{t("app.record")}</dt><dd className="mono">{a.record_number}</dd></div>}
          {a.submitted_at && <div><dt>{t("app.side.submitted")}</dt><dd>{fmtDateTime(a.submitted_at)}</dd></div>}
          {a.versions.length > 0 && <div><dt>{t("app.side.version")}</dt><dd>{a.versions[0].number}</dd></div>}
          <div><dt>{t("app.side.files")}</dt><dd>{files}</dd></div>
        </dl>
        {(b.contact_email || b.contact_phone) && (
          <div className="appside__help">
            <p>{t("signin.help")}</p>
            {b.contact_email && <a href={`mailto:${b.contact_email}?subject=${encodeURIComponent(a.record_number ?? a.name)}`}>{b.contact_email}</a>}
            {b.contact_phone && <a href={`tel:${b.contact_phone.replace(/[^+\d]/g, "")}`}>{b.contact_phone}</a>}
          </div>
        )}
      </aside>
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
            <h2 id={`d-${i}`} className="review__title">{s.title || t("app.more")}</h2>
            <dl className="review__list">{rows.map((f) => <div key={f}><dt>{props[f]?.title ?? f}</dt><dd>{show(visible[f])}</dd></div>)}</dl>
          </section>
        );
      })}
      <section className="review__section" aria-labelledby="d-cert">
        <h2 id="d-cert" className="review__title">{t("app.certification")}</h2>
        <p className="helper">{app.statement}</p>
      </section>
    </div>
  );
}

function Files({ app }: { app: Application }) {
  const label = (key: string) => app.slots.find((s) => s.key === key)?.label ?? key;
  const withFiles = app.versions.filter((v) => v.files.length);
  if (!withFiles.length) return <Empty title={t("app.files.none.title")}>{t("app.files.none.text")}</Empty>;
  return (
    <div className="review">
      {withFiles.map((v) => (
        <section key={v.number} className="review__section" aria-labelledby={`v-${v.number}`}>
          <h2 id={`v-${v.number}`} className="review__title">{t("app.version", { n: v.number })}{v.number === app.versions[0].number ? ` ${t("app.version.latest")}` : ""}</h2>
          <p className="helper">{v.frozen_at ? t("app.sent", { when: fmtDateTime(v.frozen_at) }) : t("app.not_sent")}</p>
          <ul className="applist">
            {v.files.map((f) => (
              <li key={f.id} className="applist__item">
                <div className="applist__text">
                  <span className="applist__name">{label(f.slot)}</span>
                  <span className="applist__meta">{f.name} · {fmtBytes(f.size)}{f.pages ? ` · ${plural(f.pages, "page")}` : ""}</span>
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
  if (!events.length) return <Empty title={t("app.activity.none.title")}>{t("app.activity.none.text")}</Empty>;
  const rows = [...events].reverse();
  return (
    <ol className="timeline" aria-label={t("app.activity.label")}>
      {rows.map((e) => (
        <li key={e.id} className="timeline__item">
          <span className="timeline__what">{eventWords(e, slotLabel)}</span>
          <span className="timeline__when">{fmtDateTime(e.at)}</span>
        </li>
      ))}
    </ol>
  );
}


function WithdrawDialog({ slug, id, onClose, onDone }: { slug: string; id: string; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const go = () => { setBusy(true); setError(""); api.withdrawApplication(slug, id, reason.trim()).then(onDone).catch((e) => { setError(e.message); setBusy(false); }); };
  return (
    <Modal title={t("app.withdraw.title")} onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>{t("app.withdraw.keep")}</button><button className="btn btn--danger" disabled={busy} onClick={go}>{t("app.withdraw.confirm")}</button></>}>
      <p>{t("app.withdraw.body")}</p>
      <label className="field" style={{ marginTop: 12 }}>
        <span className="field__label">{t("app.withdraw.reason")}</span>
        <textarea className="textarea" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </label>
      {error && <Notice tone="red" title={"That did not go through"}>{error}</Notice>}
    </Modal>
  );
}

function Comments({ rows, reportHref }: { rows: AppComment[]; reportHref: (round: number) => string }) {
  if (!rows.length) return <Empty title={t("app.comments.none.title")}>{t("app.comments.none.text")}</Empty>;
  const rounds = [...new Set(rows.map((r) => r.round))];
  return (
    <>
    <div className="form-actions" style={{ marginBottom: 16 }}>
      {rounds.map((n) => <a key={n} className="btn btn--tertiary btn--sm" href={reportHref(n)} download>{t("app.report", { n })}</a>)}
    </div>
    <ol className="timeline" aria-label={t("app.comments.label")}>
      {rows.map((c, i) => (
        <li key={i} className="timeline__item" style={{ flexDirection: "column", gap: 4 }}>
          <span className="timeline__what" style={{ whiteSpace: "pre-wrap" }}>{c.body}</span>
          <span className="applist__meta">{[c.where, c.code, c.quote ? `"${c.quote}"` : null].filter(Boolean).join(" · ")}{c.where || c.code || c.quote ? " · " : ""}{t("app.comment.sent", { when: fmtDateTime(c.sent_at) })}</span>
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
        <p>{app.state === "returned" ? t("app.respond.returned") : t("app.respond.comments")}</p>
        {comments.length > 0 && (
          <ol className="tocorrect" aria-label={t("app.comments.label")}>
            {comments.map((c) => (
              <li key={c.id}>
                <p className="respond__said">{c.body}</p>
                {(c.where || c.code) && <p className="applist__meta">{[c.where, c.code].filter(Boolean).join(" · ")}</p>}
              </li>
            ))}
          </ol>
        )}
        <p className="helper">{t("app.respond.copy")}</p>
        {error && <Notice tone="red" title={t("app.respond.start.failed")}>{error}</Notice>}
        <div className="form-actions"><button className="btn btn--primary" disabled={busy} onClick={start}>{t("app.respond.start")}</button></div>
      </div>
    );
  }
  return (
    <div className="respond">
      {comments.length > 0 && (
        <section aria-labelledby="rs-comments">
          <h2 id="rs-comments" className="review__title">{t("app.respond.comments.title")}</h2>
          <p className="helper">{t("app.respond.comments.help")}</p>
          <ol className="respond__list">
            {comments.map((c) => <Answer key={c.id} c={c} slug={slug} appId={app.id} track={track} />)}
          </ol>
        </section>
      )}
      <section aria-labelledby="rs-files">
        <h2 id="rs-files" className="review__title">{t("app.respond.files.title")}</h2>
        <p className="helper">{t("app.respond.files.help")}</p>
        <SlotUploads slug={slug} projectId={app.id} slots={app.slots} files={app.files} onChange={reload} />
      </section>
      <section aria-labelledby="rs-send">
        <h2 id="rs-send" className="review__title">{t("app.respond.send.title")}</h2>
        <p className="helper">{app.statement}</p>
        <Checkbox label={t("app.respond.certify")} checked={certify} onChange={() => setCertify(!certify)} />
        <label className="field" style={{ maxWidth: 420, marginTop: 12 }}>
          <span className="field__label">{t("app.respond.name")}</span>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
        </label>
        {error && <Notice tone="red" title={t("app.respond.send.failed")}>{error}</Notice>}
        <div className="form-actions"><button className="btn btn--primary" disabled={busy || !certify || !name.trim()} onClick={send}>{t("app.respond.send")}</button></div>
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
        <span className="field__label">{t("app.answer")}</span>
        <textarea className="textarea" rows={3} maxLength={2000} value={text} onChange={(e) => { setText(e.target.value); setState(""); }} onBlur={save} />
      </label>
      <span className="helper" role="status">{state === "saving" ? t("app.answer.saving") : state === "saved" ? t("app.answer.saved") : state === "failed" ? t("app.answer.failed") : ""}</span>
    </li>
  );
}
