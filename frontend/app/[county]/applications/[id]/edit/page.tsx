"use client";

import { ArrowLeft, ArrowRight, CheckmarkOutline, CircleDash, Incomplete, WarningAltFilled } from "@carbon/icons-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import FormRenderer from "@/components/FormRenderer";
import SlotUploads from "@/components/SlotUploads";
import { usePortal } from "@/components/PortalShell";
import { Empty, LoadError, Notice, Skeleton } from "@/components/ui";
import { api, type Application, type ProjectSlot, type SubmittedFile } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { layout, resolve, validate, type Answers, type FormDef, type FormError, type Section } from "@/lib/forms";

type Save = { state: "idle" | "saving" | "saved" | "failed"; at?: string; message?: string };
const DEBOUNCE_MS = 800;

/** The form narrowed to one section, for one step of the wizard (the renderer shows the sections the form lists). */
const only = (form: FormDef, section: Section): FormDef => ({ ...form, ui: { ...(form.ui ?? {}), sections: [{ ...section, description: section.description ?? undefined }] } });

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

  async function remove() {
    if (!app || !window.confirm("Delete this application? Your answers will be lost.")) return;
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
          ? <Empty title="This application was not found">It may have been deleted, or it belongs to another account.</Empty>
          : <LoadError what="your application" message={loadError} onRetry={load} />}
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
        <Notice tone="blue" title="This application has been submitted">It can no longer be changed here.</Notice>
      </div>
    );
  }

  const titleOf = (i: number) => (i === reviewStep ? "Review" : i === docsStep ? "Documents" : sections[i]?.title || "More details");
  const status = save.state === "saving" ? "Saving…" : save.state === "failed" ? "Not saved" : save.at ? `Saved ${fmtDateTime(save.at)}` : "";
  const onReview = step >= reviewStep;
  const current = step < docsStep ? sections[step] : undefined;

  return (
    <div className="portal wizard-page enter">
      {back}
      <header className="wizard__head">
        <div>
          <h1 className="page-title">{app.permit_type?.name ?? "Application"}</h1>
          <p className="page-sub">Draft. Your answers are saved as you type; you can leave and come back.</p>
        </div>
        <p className={`wizard__save wizard__save--${save.state}`} role="status" aria-live="polite">
          {save.state === "failed" && <WarningAltFilled size={16} aria-hidden />}
          {status}
          {save.state === "failed" && <button type="button" className="link-btn" onClick={() => flush(answers)}>Try again</button>}
        </p>
      </header>
      {save.state === "failed" && save.message && <Notice tone="red" title="Your latest changes are not saved yet">{save.message}</Notice>}

      <div className="wizard">
        <nav aria-label="Application steps" className="steps">
          <p className="steps__count">Step {Math.min(step, reviewStep) + 1} of {reviewStep + 1}: {titleOf(Math.min(step, reviewStep))}</p>
          <ol className="steps__list">
            {[...sections.map((_, i) => i), docsStep, reviewStep].map((i) => {
              const problems = i < docsStep ? problemsAt(i).length : i === docsStep ? missing.length : 0;
              const visited = i <= reached && i !== step;
              const Icon = i === step ? Incomplete : visited && problems ? WarningAltFilled : visited ? CheckmarkOutline : CircleDash;
              const word = i === step ? "current" : visited && problems ? `${problems} to fix` : visited ? "done" : "not started";
              return (
                <li key={i} className={`steps__item${i === step ? " is-current" : ""}${visited && problems ? " is-warn" : ""}`}>
                  <button type="button" className="steps__btn" onClick={() => go(i)} aria-current={i === step ? "step" : undefined}>
                    <Icon size={16} aria-hidden className="steps__icon" />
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
              <p className="page-sub">Upload each document as a PDF. Large drawing sets are fine; keep this page open until each file shows its state.</p>
              <SlotUploads slug={slug} projectId={app.id} slots={app.slots} files={app.files} onChange={refresh} />
            </>
          ) : current ? (
            <FormRenderer form={only(app.form, { ...current, title: "" })} answers={answers} onChange={change}
              errors={step < reached ? problemsAt(step) : []} prefix="app" />
          ) : null}
          <div className="wizard__actions">
            {step > 0 && <button type="button" className="btn btn--ghost" onClick={() => go(step - 1)}><ArrowLeft size={16} aria-hidden /> Back</button>}
            {!onReview && <button type="button" className="btn btn--primary wizard__next" onClick={() => go(step + 1)}>{step + 1 === reviewStep ? "Review application" : "Save and continue"} <ArrowRight size={16} aria-hidden /></button>}
            {onReview && (
              <button type="button" className="btn btn--primary wizard__next" disabled aria-describedby="submit-later">Submit application</button>
            )}
          </div>
          {onReview && <p id="submit-later" className="helper">Submitting arrives in the next release. Your draft and its documents are kept until then.</p>}
          <div className="wizard__danger">
            <button type="button" className="link-btn link-btn--danger" onClick={remove} disabled={deleting}>{deleting ? "Deleting…" : "Delete this application"}</button>
          </div>
        </div>
      </div>
    </div>
  );
}

function show(v: unknown): string {
  if (v === true) return "Yes";
  if (v === false) return "No";
  if (Array.isArray(v)) return v.map(show).join(", ");
  if (v && typeof v === "object") return Object.values(v).map(show).join("; ");
  return String(v).replace(/_/g, " ");
}

/** Every answer by section with a link back to its step, the problems still open, and the documents this application will need. */
/** Required slots with no usable file (a blocked file does not count). */
function missingDocs(slots: ProjectSlot[], files: SubmittedFile[]): ProjectSlot[] {
  return slots.filter((s) => s.required && !files.some((f) => f.slot === s.key && f.status !== "blocked" && f.status !== "uploading"));
}

const FILE_WORD: Record<SubmittedFile["status"], string> = { uploading: "not finished", checking: "being checked", ok: "ready", warnings: "ready, with notes", blocked: "cannot be used" };

function Review({ app, answers, sections, errors, stepOf, onEdit, docsStep, missing }: {
  app: Application; answers: Answers; sections: Section[]; errors: FormError[]; stepOf: (path: string) => number; onEdit: (step: number) => void;
  docsStep: number; missing: ProjectSlot[];
}) {
  const props = app.form.schema.properties;
  const visible = (() => { try { return resolve(app.form, answers).visible; } catch { return answers; } })();
  const labelOf = (path: string) => { const [a, b] = path.split("/"); return (b ? props[a]?.properties?.[b]?.title : props[a]?.title) ?? path; };
  return (
    <div className="review">
      {errors.length + missing.length > 0 ? (
        <Notice tone="yellow" title={errors.length + missing.length === 1 ? "1 item needs attention" : `${errors.length + missing.length} items need attention`}>
          <ul className="review__problems">
            {errors.map((e, i) => (
              <li key={i}><button type="button" className="link-btn" onClick={() => onEdit(stepOf(e.path))}>{labelOf(e.path)}</button>: {e.message}</li>
            ))}
            {missing.map((s) => (
              <li key={s.key}><button type="button" className="link-btn" onClick={() => onEdit(docsStep)}>{s.label}</button>: this document is required.</li>
            ))}
          </ul>
        </Notice>
      ) : (
        <Notice tone="green" title="Every answer and required document is in" />
      )}
      {sections.map((s, i) => {
        const rows = s.fields.filter((f) => visible[f] !== undefined);
        return (
          <section key={i} className="review__section" aria-labelledby={`rv-${i}`}>
            <div className="review__head">
              <h3 id={`rv-${i}`} className="review__title">{s.title || "More details"}</h3>
              <button type="button" className="link-btn" onClick={() => onEdit(i)}>Edit<span className="sr-only"> {s.title}</span></button>
            </div>
            {rows.length ? (
              <dl className="review__list">
                {rows.map((f) => <div key={f}><dt>{labelOf(f)}</dt><dd>{show(visible[f])}</dd></div>)}
              </dl>
            ) : <p className="helper">Nothing answered yet.</p>}
          </section>
        );
      })}
      <section className="review__section" aria-labelledby="rv-docs">
        <div className="review__head">
          <h3 id="rv-docs" className="review__title">Documents</h3>
          <button type="button" className="link-btn" onClick={() => onEdit(docsStep)}>Edit<span className="sr-only"> documents</span></button>
        </div>
        <dl className="review__list">
          {app.slots.map((s) => {
            const mine = app.files.filter((f) => f.slot === s.key);
            return (
              <div key={s.key}>
                <dt>{s.label}{s.required ? "" : " (optional)"}</dt>
                <dd>{mine.length ? mine.map((f) => `${f.name} (${FILE_WORD[f.status]})`).join(", ") : s.required ? "Not uploaded yet" : "None"}</dd>
              </div>
            );
          })}
        </dl>
      </section>
    </div>
  );
}
