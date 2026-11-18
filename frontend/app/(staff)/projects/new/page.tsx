"use client";

import { ArrowRight } from "@carbon/icons-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Checkbox, Notice, PageHead } from "@/components/ui";
import { api, ProjectForm } from "@/lib/api";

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
  const set = <K extends keyof ProjectForm>(key: K, value: ProjectForm[K]) => setForm((f) => ({ ...f, [key]: value }));

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const project = await api.createProject({ ...form, applicant_email: form.applicant_email?.trim() || null, applicant_name: form.applicant_name?.trim() || null });
      router.push(`/projects/${project.id}`);
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  return (
    <form className="page" style={{ maxWidth: 880, margin: "0 auto" }} onSubmit={save}>
      <PageHead title="New project" sub="The application form. You upload the drawings and reports on the next page." />
      {GROUPS.map((g) => (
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
      {error && <Notice tone="red" title="The project was not created">{error}</Notice>}
      <div className="form-actions">
        <button className="btn btn--primary" disabled={saving}>{saving ? "Creating…" : "Create project"} <ArrowRight size={16} aria-hidden /></button>
        <Link href="/" className="btn btn--ghost">Cancel</Link>
      </div>
    </form>
  );
}
