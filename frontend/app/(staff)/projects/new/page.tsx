"use client";

import { ArrowRight } from "@/components/icons";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useState, type ReactNode } from "react";
import FormRenderer from "@/components/FormRenderer";
import { Empty, Notice, PageHead, Skeleton } from "@/components/ui";
import { api, ProjectForm, type NewApplicationForm, type StaffCertification } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { validate, type Answers, type FormError } from "@/lib/forms";
import { useApi } from "@/lib/useApi";

type TextKey = "applicant_name" | "applicant_email" | "name" | "jurisdiction" | "address" | "parcel" | "occupancy" | "risk_category" | "code_edition" | "engineer_name" | "engineer_license";

const today = () => new Date().toISOString().slice(0, 10);

/** A staff member records an application: first what it is for, then either that permit type's own form (the questions the applicant
 *  would see) or the plain project details, then who it is for. */
export default function NewProject() {
  const router = useRouter();
  const [form, setForm] = useState<ProjectForm>({
    name: "", jurisdiction: "", submission_type: "initial", cycle: 1, new_foundations: true, structural_work: true,
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const { active } = useCounty();
  const types = useApi(active ? `public-types:${active.slug}` : null, () => api.publicPermitTypes(active!.slug));
  // The key of the permit type chosen (T3.8); null until one is.
  const [typeKey, setTypeKey] = useState<string | null>(null);
  const [def, setDef] = useState<NewApplicationForm | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [problems, setProblems] = useState<FormError[]>([]);
  const [tries, setTries] = useState(0);
  const [cert, setCert] = useState<StaffCertification>({ method: "paper", received_on: today(), note: "" });
  useEffect(() => {
    setDef(null); setAnswers({}); setProblems([]);
    if (!typeKey) return;
    let live = true;
    api.newApplicationForm(typeKey).then((d) => { if (live) setDef(d); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [typeKey]);
  useEffect(() => { if (active) setForm((f) => (f.jurisdiction ? f : { ...f, jurisdiction: active.name })); }, [active]);

  const forSomeone = !!(form.applicant_name?.trim() || form.applicant_email?.trim());
  const set = <K extends keyof ProjectForm>(key: K, value: ProjectForm[K]) => setForm((f) => ({ ...f, [key]: value }));
  const ready = !!def;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!ready) return;
    setSaving(true);
    setError("");
    try {
      let body: ProjectForm = { ...form, applicant_email: form.applicant_email?.trim() || null, applicant_name: form.applicant_name?.trim() || null };
      if (def) {
        const found = validate(def.form, answers);
        setProblems(found);
        if (found.length) { setTries((n) => n + 1); setSaving(false); return; }
        body = { ...body, name: def.name, jurisdiction: active?.name ?? "", permit_type: def.key, answers };
      }
      if (forSomeone) body = { ...body, certification: { ...cert, note: cert.note?.trim() || null } };
      const project = await api.createProject(body);
      router.push(`/projects/${project.id}`);
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  const text = (key: TextKey, label: string, opts: { required?: boolean; hint?: string; type?: string } = {}) => (
    <label className="field">
      <span className="field__label">{label}{!opts.required && <span className="fr-optional"> (optional)</span>}</span>
      <input className="input" type={opts.type ?? "text"} required={opts.required} value={form[key] ?? ""} onChange={(e) => set(key, e.target.value)} />
      {opts.hint && <span className="helper">{opts.hint}</span>}
    </label>
  );

  return (
    <form className="page dashpage formpage" onSubmit={save}>
      <PageHead title="New application" sub="Record an application that reached the county on paper, by email or at the counter. Applicants submit their own online. You add the drawings and reports on the next page." />
        <Row title="Permit type" help="It decides which questions are asked and which documents are expected.">
          {!types.data && !types.error && <Skeleton h={160} />}
          {types.error && !types.data && <Notice tone="red" title="The permit types did not load">{types.error} <button type="button" className="linkbtn" onClick={types.reload}>Try again</button></Notice>}
          {types.data && types.data.length === 0 && (
            <Empty title="No permit types yet">An application is always for one of the county&apos;s permit types. <Link href="/settings/permit-types">Set one up first</Link>.</Empty>
          )}
          {types.data && types.data.length > 0 && (
            <div className="choices" role="radiogroup" aria-label="Permit type">
              {types.data.map((p) => ({ key: p.key, name: p.name, about: p.description })).map((o) => (
                <label key={o.key || "none"} className="radio choice">
                  <input type="radio" name="permit-type" value={o.key} checked={typeKey === o.key} onChange={() => { setError(""); setTypeKey(o.key); }} />
                  <span className="radio__dot" aria-hidden />
                  <span className="choice__text"><span className="choice__name">{o.name}</span>{o.about && <span className="choice__about">{o.about}</span>}</span>
                </label>
              ))}
            </div>
          )}
        </Row>

        {typeKey && !def && !error && <p className="helper" role="status">Loading the form…</p>}
        {def && (
          <Row title="Application form" help="The same questions and rules the applicant would see online.">
            <h3 className="sr-only">{def.name}</h3>
            <FormRenderer form={def.form} answers={answers} onChange={setAnswers} errors={problems} prefix="staff" focusSummary={tries} />
          </Row>
        )}

        {ready && (
          <Row title="Applicant" help="For a set received on paper or by email. Leave it empty if there is no applicant to record.">
            <div className="form-grid">
              {text("applicant_name", "Applicant's name")}
              {text("applicant_email", "Applicant's email", { type: "email", hint: "When they log in with this email, the application is theirs to follow." })}
            </div>
            {forSomeone && (
              <fieldset className="certify enter">
                <legend className="sr-only">Certification</legend>
                <p className="certify__say">The applicant certifies that the information is true. Record how and when they did, so the county can show it.</p>
                <div className="form-grid">
                  <label className="field">
                    <span className="field__label">How did the applicant certify?</span>
                    <select className="select" value={cert.method} onChange={(e) => setCert({ ...cert, method: e.target.value as StaffCertification["method"] })}>
                      <option value="paper">On a signed paper form</option>
                      <option value="email">By email</option>
                      <option value="phone">By phone</option>
                      <option value="in_person">In person at the counter</option>
                      <option value="other">Another way</option>
                    </select>
                  </label>
                  <label className="field">
                    <span className="field__label">Date they certified</span>
                    <input className="input" type="date" required max={today()} value={cert.received_on} onChange={(e) => setCert({ ...cert, received_on: e.target.value })} />
                  </label>
                </div>
                <label className="field">
                  <span className="field__label">Note<span className="fr-optional"> (optional)</span></span>
                  <input className="input" maxLength={500} value={cert.note ?? ""} onChange={(e) => setCert({ ...cert, note: e.target.value })} />
                </label>
              </fieldset>
            )}
          </Row>
        )}

        {error && <Notice tone="red" title="The application was not created">{error}</Notice>}
        <div className="form-actions wizard__actions">
          {ready && <button className="btn btn--primary" disabled={saving}>{saving ? "Creating…" : "Create application"} <ArrowRight size={16} aria-hidden /></button>}
          <Link href="/projects" className="btn btn--ghost">Cancel</Link>
          {!ready && <span className="helper">{typeKey ? "Loading the form…" : "Choose a permit type to continue."}</span>}
        </div>
    </form>
  );
}

/** One part of the form: what it is on the left, its fields on the right, a rule between parts. */
function Row({ title, help, children }: { title: string; help: string; children: ReactNode }) {
  const id = useId();
  return (
    <section className="frow" aria-labelledby={id}>
      <div className="frow__head"><h2 id={id} className="frow__title">{title}</h2><p className="frow__help">{help}</p></div>
      <div className="frow__body">{children}</div>
    </section>
  );
}
