"use client";

import { ArrowLeft, ArrowRight, CheckmarkFilled, CheckmarkOutline, CircleDash, Incomplete, WarningAltFilled } from "@/components/icons";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import FormRenderer from "@/components/FormRenderer";
import SlotUploads from "@/components/SlotUploads";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Notice, Skeleton } from "@/components/ui";
import Illustration from "@/components/brand/Illustration";
import JourneyStrip from "@/components/JourneyStrip";
import { api, type Application, type ProjectSlot, type SubmittedFile } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { layout, resolve, validate, type Answers, type FormDef, type FormError, type Section } from "@/lib/forms";

type Save = { state: "idle" | "saving" | "saved" | "failed"; at?: string; message?: string };
const DEBOUNCE_MS = 800;

/** The form narrowed to one section, for one step of the wizard (the renderer shows the sections the form lists). */
const only = (form: FormDef, section: Section): FormDef => ({ ...form, ui: { ...(form.ui ?? {}), exclusive: true, sections: [{ ...section, description: section.description ?? undefined }] } });

/** The top-level fields that differ between two answer sets: changed ones with their value, removed ones as null (the server removes them). */
function diff(before: Answers, after: Answers): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const k of new Set([...Object.keys(before), ...Object.keys(after)])) {
    if (JSON.stringify(before[k]) !== JSON.stringify(after[k])) out[k] = k in after ? after[k] : null;
  }
  return out;
}

/** The application form (T3.3): one step per section of the permit type's form, then a review. Every change is saved a moment after typing
 * stops, so the applicant can leave and come back. Problems are shown on the steps already visited and all together on the review. */
export default function EditApplication() {
  const { id } = useParams<{ id: string }>();
  const { slug, county, me } = usePortal();
  const router = useRouter();
  const [app, setApp] = useState<Application | null>(null);
  const [loadError, setLoadError] = useState("");
  const [answers, setAnswers] = useState<Answers>({});
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [save, setSave] = useState<Save>({ state: "idle" });
  const [deleting, setDeleting] = useState(false);
  const [certify, setCertify] = useState(false);
  const [signer, setSigner] = useState("");
  const [sending, setSending] = useState(false);
  const [refused, setRefused] = useState("");
  const saved = useRef<Answers>({});
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  const load = useCallback(async () => {
    setLoadError("");
    try {
      const found = await api.application(slug, id);
      setApp(found);
      setAnswers(found.answers);
      saved.current = found.answers;
      const at = found.draft_step ?? 0;
      setStep(at);
      setReached(at);
      setSave({ state: "saved", at: found.updated_at ?? found.created_at });
    } catch (e) {
      setLoadError((e as Error).message);
    }
  }, [slug, id]);

  useEffect(() => {
    if (me === null) router.replace(`/${slug}/login?next=${encodeURIComponent(`/${slug}/applications/${id}/edit`)}`);
    else if (me) load();
  }, [me, load, router, slug, id]);

  const sections = useMemo(() => (app ? layout(app.form) : []), [app]);
  const docsStep = sections.length;
  const reviewStep = sections.length + 1;
  const missing = app ? missingDocs(app.slots, app.files) : [];

  // Files and slots change without touching the answers: refresh only them; while the server checks a file, look again every 2 s.
  const refresh = useCallback(async () => {
    try {
      const found = await api.application(slug, id);
      setApp((a) => (a ? { ...a, files: found.files, slots: found.slots } : found));
    } catch { /* the next look tries again */ }
  }, [slug, id]);
  const checking = !!app?.files.some((f) => f.status === "checking");
  useEffect(() => {
    if (!checking) return;
    const t = setInterval(refresh, 2000);
    return () => clearInterval(t);
  }, [checking, refresh]);
  const errors: FormError[] = useMemo(() => {
    if (!app) return [];
    try { return validate(app.form, answers); } catch { return app.errors; }
  }, [app, answers]);
  // Which step each problem belongs to: by its top-level field.
  const stepOf = useMemo(() => {
    const m = new Map<string, number>();
    sections.forEach((s, i) => s.fields.forEach((f) => m.set(f, i)));
    return (path: string) => m.get(path.split("/")[0]) ?? 0;
  }, [sections]);
  const problemsAt = (i: number) => errors.filter((e) => stepOf(e.path) === i);

  const flush = useCallback(async (next: Answers, nextStep?: number) => {
    if (!app) return;
    const changed = diff(saved.current, next);
    if (!Object.keys(changed).length && nextStep === undefined) return;
    setSave({ state: "saving" });
    try {
      const reply = await api.saveApplication(slug, app.id, { ...(Object.keys(changed).length ? { answers: changed } : {}), ...(nextStep !== undefined ? { step: nextStep } : {}) });
      saved.current = reply.answers;
      setSave({ state: "saved", at: reply.updated_at ?? undefined });
    } catch (e) {
      setSave({ state: "failed", message: (e as Error).message });
    }
  }, [app, slug]);

  function change(next: Answers) {
    setAnswers(next);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => flush(next), DEBOUNCE_MS);
  }

  // Save what is pending when the page is left.
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (save.state === "saving" || save.state === "failed") e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [save.state]);

  function go(to: number) {
    if (timer.current) clearTimeout(timer.current);
    setStep(to);
    setReached((r) => Math.max(r, to));
    flush(answers, Math.min(to, 100));
    window.scrollTo({ top: 0 });
    requestAnimationFrame(() => heading.current?.focus());
  }

  async function submit() {
    if (!app) return;
    setSending(true);
    setRefused("");
    try {
      await flush(answers);
      const reply = await api.submitApplication(slug, app.id, { certify, name: signer });
      setApp(reply);
      window.scrollTo({ top: 0 });
    } catch (e) {
      setRefused((e as Error).message);
      refresh();
    } finally {
      setSending(false);
    }
  }

  async function remove() {
    if (!app || !window.confirm(t("edit.delete.confirm"))) return;
    setDeleting(true);
    try {
      await api.deleteApplication(slug, app.id);
      router.replace(`/${slug}`);
    } catch (e) {
      setDeleting(false);
      setSave({ state: "failed", message: (e as Error).message });
    }
  }

  const back = <Link href={`/${slug}`} className="portal__back"><ArrowLeft size={16} aria-hidden /> {county.branding.display_name || county.name}</Link>;
  if (loadError) {
    return (
      <div className="portal portal--narrow enter">
        {back}
        {/not found/i.test(loadError)
          ? <Empty scene="error" title={t("edit.missing.title")}>{t("edit.missing.text")}</Empty>
          : <LoadError what={t("edit.what")} message={loadError} onRetry={load} />}
      </div>
    );
  }
  if (!app) {
    return (
      <div className="portal wizard-page" aria-busy="true">
        <Skeleton w="40%" h={32} />
        <div className="wizard"><Skeleton h={200} /><div style={{ display: "grid", gap: 16 }}><Skeleton w="50%" h={20} /><Skeleton h={48} /><Skeleton h={48} /><Skeleton h={48} /></div></div>
      </div>
    );
  }
  if (app.state !== "draft") {
    return (
      <div className="portal portal--narrow enter">
        {back}
        <div className="submitted">
          <Illustration scene="done" width={160} animate />
          <h1 className="page-title">{t("edit.done.title")}</h1>
          {app.record_number && <p className="submitted__number">{t("app.record")} <strong>{app.record_number}</strong></p>}
          <p className="page-sub">
            {app.submitted_at ? t("edit.done.text.at", { name: app.permit_type?.name ?? t("app.title.none"), when: fmtDateTime(app.submitted_at) }) : t("edit.done.text", { name: app.permit_type?.name ?? t("app.title.none") })}
          </p>
          <JourneyStrip state={app.state} turn={app.turn} />
          <section aria-labelledby="next-title" className="next">
            <h2 id="next-title" className="review__title">{t("edit.next.title")}</h2>
            <ol className="next__list">
              <li>{t("edit.next.1")}</li>
              <li>{t("edit.next.2")}</li>
              <li>{t("edit.next.3")}</li>
            </ol>
          </section>
          <p className="helper">{t("edit.done.help")}</p>
          <Link href={`/${slug}`} className="btn btn--tertiary" style={{ justifySelf: "start" }}><ArrowLeft size={16} aria-hidden /> {t("edit.done.back", { name: app.county.name })}</Link>
        </div>
      </div>
    );
  }

  const titleOf = (i: number) => (i === reviewStep ? t("edit.step.review") : i === docsStep ? t("edit.step.documents") : sections[i]?.title || t("app.more"));
  const status = save.state === "saving" ? t("app.answer.saving") : save.state === "failed" ? t("edit.save.failed") : save.at ? t("edit.save.at", { when: fmtDateTime(save.at) }) : "";
  const onReview = step >= reviewStep;
  const pending = app.files.some((f) => f.status === "uploading" || f.status === "checking");
  const unusable = app.files.some((f) => f.status === "blocked");
  const ready = errors.length === 0 && missing.length === 0 && !pending && !unusable;
  const blocker = errors.length || missing.length ? t("edit.blocker.fix")
    : pending ? t("edit.blocker.wait")
    : unusable ? t("edit.blocker.remove") : "";
  const current = step < docsStep ? sections[step] : undefined;

  return (
    <div className="enter">
      <header className="band band--compact">
        <div className="band__in">
          {back}
          <div className="wizard__head">
            <div>
              <h1 className="band__title">{app.name || (app.permit_type?.name ?? t("app.title.none"))}</h1>
              <p className="band__lead">{app.permit_type && app.name !== app.permit_type.name ? `${app.permit_type.name} · ` : ""}{t("edit.draft")}</p>
            </div>
            <p className={`wizard__save wizard__save--${save.state}`} role="status" aria-live="polite">
              {save.state === "failed" && <WarningAltFilled size={16} aria-hidden />}
              {status}
              {save.state === "failed" && <button type="button" className="link-btn" onClick={() => flush(answers)}>{t("edit.try_again")}</button>}
            </p>
          </div>
        </div>
      </header>
      <div className="portal wizard-page">
      {save.state === "failed" && save.message && <Notice tone="red" title={t("edit.save.notice")}>{save.message}</Notice>}

      <div className="wizard">
        <nav aria-label={t("edit.steps")} className="steps">
          <p className="steps__count">{t("edit.step.count", { n: Math.min(step, reviewStep) + 1, total: reviewStep + 1, title: titleOf(Math.min(step, reviewStep)) })}</p>
          <ol className="steps__list">
            {[...sections.map((_, i) => i), docsStep, reviewStep].map((i) => {
              const problems = i < docsStep ? problemsAt(i).length : i === docsStep ? missing.length : 0;
              const visited = i <= reached && i !== step;
              const node = i === step ? "current" : visited && problems ? "warn" : visited ? "done" : "todo";
              const word = i === step ? t("edit.word.current") : visited && problems ? t("edit.word.fix", { n: problems }) : visited ? t("edit.word.done") : t("edit.word.todo");
              return (
                <li key={i} className={`steps__item${i === step ? " is-current" : ""}${visited && problems ? " is-warn" : ""}`}>
                  <button type="button" className="steps__btn" onClick={() => go(i)} aria-current={i === step ? "step" : undefined}>
                    <span className="journey__node steps__node" data-status={node} aria-hidden>{node === "done" ? <CheckmarkFilled size={12} /> : node === "warn" ? "!" : null}</span>
                    <span className="steps__title">{titleOf(i)}</span>
                    <span className="sr-only">, {word}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>

        <div className="wizard__body">
          <h2 ref={heading} tabIndex={-1} className="wizard__title">{titleOf(Math.min(step, reviewStep))}</h2>
          {onReview ? (
            <Review app={app} answers={answers} sections={sections} errors={errors} stepOf={stepOf} onEdit={go} docsStep={docsStep} missing={missing} />
          ) : step === docsStep ? (
            <>
              <p className="page-sub">{t("edit.upload.help")}</p>
              <Documents slug={slug} app={app} onChange={refresh} />
            </>
          ) : current ? (
            <FormRenderer form={only(app.form, { ...current, title: "" })} answers={answers} onChange={change}
              errors={step < reached ? problemsAt(step) : []} prefix="app" />
          ) : null}
          <div className="wizard__actions">
            {step > 0 && <button type="button" className="btn btn--ghost" onClick={() => go(step - 1)}><ArrowLeft size={16} aria-hidden /> {t("edit.back")}</button>}
            {!onReview && <button type="button" className="btn btn--primary wizard__next" onClick={() => go(step + 1)}>{step + 1 === reviewStep ? t("edit.next.review") : t("edit.next")} <ArrowRight size={16} aria-hidden /></button>}
          </div>
          {onReview && (
            <section className="certify" aria-labelledby="certify-title">
              <h3 id="certify-title" className="review__title">{t("edit.certify")}</h3>
              <label className="check">
                <input type="checkbox" checked={certify} onChange={(e) => setCertify(e.target.checked)} disabled={!ready || sending} />
                <span className="check__box" aria-hidden><svg viewBox="0 0 16 16" width="16" height="16"><path d="M3.5 8.4 6.6 11.5 12.5 4.8" /></svg></span>
                <span className="check__label">{app.statement}</span>
              </label>
              <div className="field certify__name">
                <label className="field__label" htmlFor="signer">{t("edit.signer")}</label>
                <input id="signer" className="input" autoComplete="name" value={signer} onChange={(e) => setSigner(e.target.value)} disabled={!ready || sending} />
                <span className="helper">{t("edit.signer.help")}</span>
              </div>
              {refused && <Notice tone="red" title={t("edit.refused")}>{refused}</Notice>}
              {!ready && <p id="submit-blocker" className="helper">{blocker}</p>}
              <button type="button" className="btn btn--primary certify__go" onClick={submit}
                disabled={!ready || !certify || !signer.trim() || sending} aria-describedby={!ready ? "submit-blocker" : undefined}>
                {sending ? t("edit.submitting") : t("edit.submit")}
              </button>
            </section>
          )}
          <div className="wizard__danger">
            <button type="button" className="link-btn link-btn--danger" onClick={remove} disabled={deleting}>{deleting ? t("edit.deleting") : t("edit.delete")}</button>
          </div>
        </div>
      </div>
      </div>
    </div>
  );
}

function show(v: unknown): string {
  if (v === true) return t("common.yes");
  if (v === false) return t("common.no");
  if (Array.isArray(v)) return v.map(show).join(", ");
  if (v && typeof v === "object") return Object.values(v).map(show).join("; ");
  return String(v).replace(/_/g, " ");
}

/** Every answer by section with a link back to its step, the problems still open, and the documents this application will need. */
/** Required slots with no usable file (a blocked file does not count). */
function missingDocs(slots: ProjectSlot[], files: SubmittedFile[]): ProjectSlot[] {
  return slots.filter((s) => s.required && !files.some((f) => f.slot === s.key && f.status !== "blocked" && f.status !== "uploading"));
}

const fileWord = (status: SubmittedFile["status"]): string => t(`edit.file.${status}`);

/** The documents step: what this application needs now (and anything already added) first; the rest folded away. */
function Documents({ slug, app, onChange }: { slug: string; app: Application; onChange: () => void }) {
  const needed = app.slots.filter((s) => s.required || app.files.some((f) => f.slot === s.key));
  const others = app.slots.filter((s) => !needed.includes(s));
  if (!needed.length) return <SlotUploads slug={slug} projectId={app.id} slots={app.slots} files={app.files} onChange={onChange} />;
  return (
    <>
      <SlotUploads slug={slug} projectId={app.id} slots={needed} files={app.files} onChange={onChange} />
      {others.length > 0 && (
        <details className="moredocs">
          <summary>{t("edit.docs.more", { n: others.length })}</summary>
          <SlotUploads slug={slug} projectId={app.id} slots={others} files={app.files} onChange={onChange} />
        </details>
      )}
    </>
  );
}

function Review({ app, answers, sections, errors, stepOf, onEdit, docsStep, missing }: {
  app: Application; answers: Answers; sections: Section[]; errors: FormError[]; stepOf: (path: string) => number; onEdit: (step: number) => void;
  docsStep: number; missing: ProjectSlot[];
}) {
  const props = app.form.schema.properties;
  const visible = (() => { try { return resolve(app.form, answers).visible; } catch { return answers; } })();
  const labelOf = (path: string) => { const [a, b] = path.split("/"); return (b ? props[a]?.properties?.[b]?.title : props[a]?.title) ?? path; };
  const empty = sections.map((s, i) => ({ i, title: s.title || t("app.more"), n: s.fields.filter((f) => visible[f] !== undefined).length })).filter((s) => s.n === 0);
  return (
    <div className="review">
      {errors.length + missing.length > 0 ? (
        <Notice tone="yellow" title={errors.length + missing.length === 1 ? t("edit.review.attention.one") : t("edit.review.attention.many", { n: errors.length + missing.length })}>
          <ul className="review__problems">
            {errors.map((e, i) => (
              <li key={i}><button type="button" className="link-btn" onClick={() => onEdit(stepOf(e.path))}>{labelOf(e.path)}</button>: {e.message}</li>
            ))}
            {missing.map((s) => (
              <li key={s.key}><button type="button" className="link-btn" onClick={() => onEdit(docsStep)}>{s.label}</button>: {t("edit.review.required")}</li>
            ))}
          </ul>
        </Notice>
      ) : (
        <Notice tone="green" title={t("edit.review.ok")} />
      )}
      {sections.map((s, i) => {
        const rows = s.fields.filter((f) => visible[f] !== undefined);
        if (!rows.length) return null;
        return (
          <section key={i} className="review__section" aria-labelledby={`rv-${i}`}>
            <div className="review__head">
              <h3 id={`rv-${i}`} className="review__title">{s.title || t("app.more")}</h3>
              <button type="button" className="link-btn" onClick={() => onEdit(i)}>{t("edit.review.edit")}<span className="sr-only"> {s.title}</span></button>
            </div>
            <dl className="review__list">
              {rows.map((f) => <div key={f}><dt>{labelOf(f)}</dt><dd>{show(visible[f])}</dd></div>)}
            </dl>
          </section>
        );
      })}
      {empty.length > 0 && (
        <p className="review__empty">{t("edit.review.unanswered")} {empty.map((e, k) => (
          <span key={e.i}><button type="button" className="link-btn" onClick={() => onEdit(e.i)}>{e.title}</button>{k < empty.length - 1 && ", "}</span>
        ))}</p>
      )}
      <section className="review__section" aria-labelledby="rv-docs">
        <div className="review__head">
          <h3 id="rv-docs" className="review__title">{t("edit.step.documents")}</h3>
          <button type="button" className="link-btn" onClick={() => onEdit(docsStep)}>{t("edit.review.edit")}<span className="sr-only"> {t("edit.step.documents").toLowerCase()}</span></button>
        </div>
        <dl className="review__list">
          {app.slots.filter((s) => s.required || app.files.some((f) => f.slot === s.key)).map((s) => {
            const mine = app.files.filter((f) => f.slot === s.key);
            return (
              <div key={s.key}>
                <dt>{s.label}{s.required ? "" : ` ${t("edit.review.optional")}`}</dt>
                <dd>{mine.length ? mine.map((f) => `${f.name} (${fileWord(f.status)})`).join(", ") : t("edit.review.not_uploaded")}</dd>
              </div>
            );
          })}
        </dl>
        {!app.slots.some((s) => s.required || app.files.some((f) => f.slot === s.key)) && <p className="helper">{t("edit.review.no_files")}</p>}
      </section>
    </div>
  );
}
