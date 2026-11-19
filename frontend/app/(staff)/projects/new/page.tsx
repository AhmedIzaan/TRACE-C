"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import FormRenderer from "@/components/FormRenderer";
import { Checkbox, Notice, PageHead } from "@/components/ui";
import { api, ProjectForm, type NewApplicationForm, type StaffCertification } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { validate, type Answers, type FormError } from "@/lib/forms";
import { useApi } from "@/lib/useApi";

type TextKey = "applicant_name" | "applicant_email" | "name" | "jurisdiction" | "address" | "parcel" | "permit_type" | "occupancy" | "risk_category" | "code_edition" | "engineer_name" | "engineer_license";
type Group = { legend: string; fields: [TextKey, string, boolean, string?][] };

const GROUPS: Group[] = [
  { legend: "Project", fields: [
    ["name", "Project name", true], ["jurisdiction", "Jurisdiction (county or city)", true],
    ["permit_type", "Permit type", false], ["code_edition", "Code edition claimed", false, "For example 2022 CBC"],
  ] },
  { legend: "Site", fields: [
    ["address", "Site address", false], ["parcel", "Parcel number (APN)", false],
    ["occupancy", "Occupancy group", false], ["risk_category", "Risk category", false],
  ] },
  { legend: "Engineer of record", fields: [
    ["engineer_name", "Name", false], ["engineer_license", "License number", false],
  ] },
  { legend: "Applicant (optional)", fields: [
    ["applicant_name", "Applicant's name", false], ["applicant_email", "Applicant's email", false, "For a walk-in or emailed set. When they log in with this email, the application is theirs to follow."],
  ] },
];

export default function NewProject() {
  const router = useRouter();
  const [form, setForm] = useState<ProjectForm>({
    name: "", jurisdiction: "", submission_type: "initial", cycle: 1, new_foundations: true, structural_work: true,
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  // A permit type of the county: its form is filled in here, as the applicant would (T3.8). None: the older project form.
  const { active } = useCounty();
  const types = useApi(active ? `public-types:${active.slug}` : null, () => api.publicPermitTypes(active!.slug));
  const [typeKey, setTypeKey] = useState("");
  const [def, setDef] = useState<NewApplicationForm | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [problems, setProblems] = useState<FormError[]>([]);
  const [cert, setCert] = useState<StaffCertification>({ method: "paper", received_on: new Date().toISOString().slice(0, 10), note: "" });
  useEffect(() => {
    setDef(null); setAnswers({}); setProblems([]);
    if (!typeKey) return;
    let live = true;
    api.newApplicationForm(typeKey).then((d) => { if (live) setDef(d); }, (e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [typeKey]);
  const forSomeone = !!(form.applicant_name?.trim() || form.applicant_email?.trim());
  const set = <K extends keyof ProjectForm>(key: K, value: ProjectForm[K]) => setForm((f) => ({ ...f, [key]: value }));

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      let body: ProjectForm = { ...form, applicant_email: form.applicant_email?.trim() || null, applicant_name: form.applicant_name?.trim() || null };
      if (def) {
        const found = validate(def.form, answers);
        setProblems(found);
        if (found.length) { setSaving(false); return; }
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

  return (
    <form className="page" style={{ maxWidth: 1056, margin: "0 auto" }} onSubmit={save}>
      <PageHead title="New project" sub="The application form. You upload the drawings and reports on the next page." />
      <fieldset className="fieldset enter">
        <legend>Permit type</legend>
        <label className="field">
          <span className="field__label">What is the application for?</span>
          <select className="select" value={typeKey} onChange={(e) => { setError(""); setTypeKey(e.target.value); }}>
            <option value="">No permit type (the project form below)</option>
            {(types.data ?? []).map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
          </select>
          <span className="helper">Choose one of the county&apos;s permit types to fill in its form for the applicant, with the same questions and rules they would see.</span>
        </label>
      </fieldset>
      {typeKey && !def && !error && <p className="helper" role="status">Loading the form…</p>}
      {def && (
        <fieldset className="fieldset enter">
          <legend>{def.name}</legend>
          <h2 className="sr-only">{def.name}</h2>
          <FormRenderer form={def.form} answers={answers} onChange={setAnswers} errors={problems} prefix="staff" />
        </fieldset>
      )}
      {GROUPS.filter((g) => !def || g.legend.startsWith("Applicant")).map((g) => (
        <fieldset className="fieldset enter" key={g.legend}>
          <legend>{g.legend}</legend>
          <div className="form-grid">
            {g.fields.map(([key, label, required, hint]) => (
              <label className="field" key={key}>
                <span className="field__label">{label}{required ? " (required)" : ""}</span>
                <input className="input" type={key === "applicant_email" ? "email" : "text"} required={required} value={form[key] ?? ""} onChange={(e) => set(key, e.target.value)} />
                {hint && <span className="helper">{hint}</span>}
              </label>
            ))}
          </div>
        </fieldset>
      ))}
      {forSomeone && (
        <fieldset className="fieldset enter">
          <legend>Certification</legend>
          <p className="helper" style={{ marginBottom: 16 }}>The applicant certifies that the information is true. Record how and when they did, so the county can show it.</p>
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
              <input className="input" type="date" required max={new Date().toISOString().slice(0, 10)} value={cert.received_on} onChange={(e) => setCert({ ...cert, received_on: e.target.value })} />
            </label>
          </div>
          <label className="field" style={{ marginTop: 16 }}>
            <span className="field__label">Note (optional)</span>
            <input className="input" maxLength={500} value={cert.note ?? ""} onChange={(e) => setCert({ ...cert, note: e.target.value })} />
          </label>
        </fieldset>
      )}
      {!def && (
      <fieldset className="fieldset enter">
        <legend>Submission</legend>
        <div className="form-grid">
          <label className="field">
            <span className="field__label">Submission type</span>
            <select className="select" value={form.submission_type} onChange={(e) => set("submission_type", e.target.value as ProjectForm["submission_type"])}>
              <option value="initial">Initial submission</option>
              <option value="resubmittal">Resubmittal</option>
            </select>
          </label>
          <label className="field">
            <span className="field__label">Review cycle</span>
            <input className="input" type="number" min={1} value={form.cycle} onChange={(e) => set("cycle", Number(e.target.value))} />
          </label>
        </div>
        <label className="field" style={{ marginTop: 24 }}>
          <span className="field__label">Scope of work</span>
          <textarea className="textarea" rows={3} value={form.scope ?? ""} onChange={(e) => set("scope", e.target.value)} />
        </label>
        <div className="checks">
          <Checkbox label="New foundations (a geotechnical report is required)" checked={form.new_foundations} onChange={() => set("new_foundations", !form.new_foundations)} />
          <Checkbox label="Structural work (calculations are expected)" checked={form.structural_work} onChange={() => set("structural_work", !form.structural_work)} />
        </div>
      </fieldset>
      )}
      {error && <Notice tone="red" title="The project was not created">{error}</Notice>}
      <div className="form-actions">
        <button className="btn btn--primary" disabled={saving}>{saving ? "Creating…" : "Create project"} <ArrowRight size={16} aria-hidden /></button>
        <Link href="/" className="btn btn--ghost">Cancel</Link>
      </div>
    </form>
  );
}
