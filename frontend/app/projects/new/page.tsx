"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ProjectForm } from "@/lib/api";

const TEXT_FIELDS: [keyof ProjectForm, string, boolean][] = [
  ["name", "Project name", true],
  ["jurisdiction", "Jurisdiction (county or city)", true],
  ["address", "Site address", false],
  ["parcel", "Parcel number (APN)", false],
  ["permit_type", "Permit type", false],
  ["occupancy", "Occupancy group", false],
  ["risk_category", "Risk category", false],
  ["code_edition", "Code edition claimed (e.g. 2022 CBC)", false],
  ["engineer_name", "Engineer of record", false],
  ["engineer_license", "Engineer license number", false],
];

export default function NewProject() {
  const router = useRouter();
  const [form, setForm] = useState<ProjectForm>({
    name: "", jurisdiction: "", submission_type: "initial", cycle: 1, new_foundations: true, structural_work: true,
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (key: keyof ProjectForm, value: unknown) => setForm({ ...form, [key]: value });

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    try {
      const project = await api.createProject(form);
      router.push(`/projects/${project.id}`);
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save}>
      <h1>New project</h1>
      <div className="muted">The application form. Documents are uploaded on the next page.</div>
      <div className="panel" style={{ marginTop: 18 }}>
        <div className="grid">
          {TEXT_FIELDS.map(([key, label, required]) => (
            <label className="field" key={key}>
              {label}{required && " *"}
              <input required={required} value={(form[key] as string) ?? ""} onChange={(e) => set(key, e.target.value)} />
            </label>
          ))}
          <label className="field">
            Submission
            <select value={form.submission_type} onChange={(e) => set("submission_type", e.target.value)}>
              <option value="initial">Initial submission</option>
              <option value="resubmittal">Resubmittal</option>
            </select>
          </label>
          <label className="field">
            Review cycle
            <input type="number" min={1} value={form.cycle} onChange={(e) => set("cycle", Number(e.target.value))} />
          </label>
        </div>
        <label className="field" style={{ marginTop: 12 }}>
          Scope of work
          <textarea rows={2} value={form.scope ?? ""} onChange={(e) => set("scope", e.target.value)} />
        </label>
        <div className="row" style={{ marginTop: 12 }}>
          <label><input type="checkbox" style={{ width: "auto" }} checked={form.new_foundations} onChange={(e) => set("new_foundations", e.target.checked)} /> New foundations (geotechnical report required)</label>
          <label><input type="checkbox" style={{ width: "auto" }} checked={form.structural_work} onChange={(e) => set("structural_work", e.target.checked)} /> Structural work (calculations expected)</label>
        </div>
      </div>
      {error && <p className="error">{error}</p>}
      <button disabled={saving}>{saving ? "Saving…" : "Create project"}</button>
    </form>
  );
}
