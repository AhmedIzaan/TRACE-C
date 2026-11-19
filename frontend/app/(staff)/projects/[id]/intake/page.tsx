"use client";

import { ArrowRight, CheckmarkFilled, ErrorFilled, InformationFilled, WarningAltFilled } from "@carbon/icons-react";
import Link from "next/link";
import { useState } from "react";
import { Empty, LoadError, Notice, PageHead, Skeleton, Tag } from "@/components/ui";
import { api, STAFF_STATE, type Check } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useProjectData } from "@/lib/data";
import { agentLabel } from "@/lib/findings";
import { plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";
import { useViewer } from "@/lib/viewer";

const INTAKE_AGENTS = ["completeness", "sheet_index"];
const LEVEL = { blocked: { tone: "red", icon: ErrorFilled, word: "Cannot be used" }, warning: { tone: "yellow", icon: WarningAltFilled, word: "Check" }, info: { tone: "blue", icon: InformationFilled, word: "Note" } } as const;

/** Intake (T4.2, D9): the checks on a submission, and the person's decision: accept it into review, or return it with a message. */
export default function IntakePage() {
  const { id, project, findings, findingsApi } = useProjectData();
  const { active } = useCounty();
  const viewer = useViewer();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const can = !!access.data?.actions.includes("intake.decide");
  const slots = useApi(`p:${id}:slots`, () => api.slots(id));
  const [returning, setReturning] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const p = project.data;

  if (project.error && !p) return <div className="page"><LoadError what="the application" message={project.error} onRetry={project.reload} /></div>;
  if (!p) return <div className="page"><Skeleton w="40%" h={32} /><Skeleton h={160} style={{ marginTop: 24 }} /></div>;

  const state = p.state ?? "in_review";
  const atIntake = state === "intake";
  const checks: Check[] = p.intake.project_checks;
  const mine = findings.filter((f) => INTAKE_AGENTS.includes(f.agent));

  async function decide(run: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await run();
      invalidate(`p:${id}:`);
      await project.reload();
      setReturning(false);
      setMessage("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page" style={{ maxWidth: 1056 }}>
      <PageHead title="Intake" docTitle={`${p.name} intake`}
        sub="What the system found in the submission. You decide: accept it into review, or send it back to the applicant with what to fix." />

      <div className="intake__state">
        <Tag tone={atIntake ? "blue" : state === "returned" ? "yellow" : "gray"}>{STAFF_STATE[state]}</Tag>
        {p.record_number && <span className="helper mono">{p.record_number}</span>}
      </div>

      {state === "processing" || state === "submitted" ? (
        <Notice tone="blue" title="The system is still reading the documents">This page fills in when processing finishes. You can leave it open.</Notice>
      ) : null}
      {!atIntake && state !== "processing" && state !== "submitted" && (
        <Notice tone={state === "returned" ? "yellow" : "green"} title={state === "returned" ? "This application was returned to the applicant" : state === "in_review" ? "This application was accepted into review" : `This application is ${STAFF_STATE[state].toLowerCase()}`}>
          {state === "in_review" ? "The findings are on the Findings page." : undefined}
        </Notice>
      )}

      <section className="intake__section" aria-labelledby="in-docs">
        <h2 id="in-docs" className="section__title">Required documents</h2>
        {slots.error && !slots.data && <LoadError what="the documents" message={slots.error} onRetry={slots.reload} />}
        {!slots.data && !slots.error && <Skeleton h={80} />}
        {slots.data && (
          <ul className="applist">
            {slots.data.map((s) => {
              const files = p.files.filter((f) => f.slot === s.key);
              const ok = files.some((f) => f.status === "ok" || f.status === "warnings");
              return (
                <li key={s.key} className="applist__item">
                  <div className="applist__text">
                    <span className="applist__name">{s.label}{s.required ? "" : " (optional)"}</span>
                    <span className="applist__meta">{files.length ? files.map((f) => f.name).join(", ") : s.required ? "Not uploaded" : "None"}</span>
                  </div>
                  {ok ? <Tag tone="green" icon={CheckmarkFilled}>Received</Tag> : s.required ? <Tag tone="red" icon={ErrorFilled}>Missing</Tag> : <Tag>None</Tag>}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="intake__section" aria-labelledby="in-checks">
        <h2 id="in-checks" className="section__title">File checks</h2>
        {checks.length === 0 && p.intake.files.every((f) => f.checks.length === 0)
          ? <p className="helper">Every file passed the checks with nothing to note.</p>
          : (
            <ul className="applist">
              {[...checks.map((c) => ({ c, file: null as string | null })), ...p.intake.files.flatMap((f) => f.checks.map((c) => ({ c, file: f.name })))].map(({ c, file }, i) => {
                const L = LEVEL[c.level];
                return (
                  <li key={i} className="applist__item">
                    <div className="applist__text">
                      <span>{c.message}</span>
                      {file && <span className="applist__meta">{file}</span>}
                    </div>
                    <Tag tone={L.tone} icon={L.icon}>{L.word}</Tag>
                  </li>
                );
              })}
            </ul>
          )}
      </section>

      <section className="intake__section" aria-labelledby="in-find">
        <h2 id="in-find" className="section__title">Completeness and sheet index</h2>
        {findingsApi.loading && !findingsApi.data && <Skeleton h={80} />}
        {!!findingsApi.data && mine.length === 0 && <p className="helper">The completeness and sheet-index checks found nothing to flag.</p>}
        {mine.length > 0 && (
          <ul className="applist">
            {mine.map((f) => (
              <li key={f.id} className="applist__item">
                <div className="applist__text">
                  <span>{f.sentence}</span>
                  <span className="applist__meta">{agentLabel(f.agent)}{f.where ? ` · ${f.where}` : ""}</span>
                </div>
                {f.pageId
                  ? <button className="btn btn--ghost btn--sm" onClick={() => viewer.open(f.pageId!, { focus: f.focus })}>Open</button>
                  : <Tag tone={f.tone}>{f.status}</Tag>}
              </li>
            ))}
          </ul>
        )}
        <p className="helper" style={{ marginTop: 12 }}>{plural(findings.length, "finding")} in all. <Link href={`/projects/${id}/findings`}>See every finding <ArrowRight size={14} aria-hidden style={{ verticalAlign: "-2px" }} /></Link></p>
      </section>

      {atIntake && (
        <section className="intake__decide" aria-labelledby="in-decide">
          <h2 id="in-decide" className="section__title">Your decision</h2>
          {!can && !access.loading && <p className="helper">Only county staff who review applications can decide at intake.</p>}
          {error && <Notice tone="red" title="That did not go through">{error}</Notice>}
          {can && !returning && (
            <div className="form-actions">
              <button className="btn btn--primary" disabled={busy} onClick={() => decide(() => api.acceptIntake(id))}>Accept into review <ArrowRight size={16} aria-hidden /></button>
              <button className="btn btn--tertiary" disabled={busy} onClick={() => setReturning(true)}>Return to applicant</button>
            </div>
          )}
          {can && returning && (
            <div className="intake__return">
              <label className="field">
                <span className="field__label">What should the applicant fix? They will read this exactly as written.</span>
                <textarea className="textarea" rows={5} maxLength={1000} value={message} onChange={(e) => setMessage(e.target.value)} autoFocus />
                <span className="helper">{message.length} of 1000 characters</span>
              </label>
              <div className="form-actions">
                <button className="btn btn--primary" disabled={busy || !message.trim()} onClick={() => decide(() => api.returnIntake(id, message.trim()))}>Return to applicant</button>
                <button className="btn btn--ghost" disabled={busy} onClick={() => { setReturning(false); setError(""); }}>Cancel</button>
              </div>
            </div>
          )}
        </section>
      )}
      {!atIntake && state === "in_review" && findings.length === 0 && !findingsApi.loading && <Empty title="No findings yet">Findings appear here once extraction has run.</Empty>}
    </div>
  );
}
