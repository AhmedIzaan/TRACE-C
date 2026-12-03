"use client";

import { Add, ArrowDown, ArrowUp, Download, TrashCan } from "@/components/icons";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import FormRenderer from "@/components/FormRenderer";
import FormBuilder from "@/components/permit/FormBuilder";
import { stableJson } from "@/components/WorkflowTestPanel";
import JsonEditor from "@/components/permit/JsonEditor";
import RuleEditor from "@/components/permit/RuleEditor";
import { Checkbox, Empty, LoadError, Notice, PageHead, Segmented, TableSkeleton, Tabs, Tag } from "@/components/ui";
import { api, ApiError, type AnswersCheck, type ConfigContent, type WorkflowChoice, type ConfigProblem, type ConfigSlot, type PermitTypeDetail, type SlotKind } from "@/lib/api";
import { initialAnswers, validate as validateAnswers, type Answers, type FieldSpec, type FormDef } from "@/lib/forms";
import { fmtDate, fmtDateTime, plural } from "@/lib/format";
import { useCounty } from "@/lib/county";
import { invalidate, useApi } from "@/lib/useApi";
import { useUrlTab } from "@/lib/useUrlTab";

const TABS = ["slots", "form", "workflow", "settings", "versions"] as const;
type Tab = (typeof TABS)[number];
const KINDS: Record<SlotKind, string> = { drawings: "Drawing set", report: "Report", other: "Other document" };
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));

// ---------- review workflow (T5.3): which workflow runs, which checks are on, which queue a person's step goes to ----------

const DEFAULT_WORKFLOW = "one_reviewer";
const WorkflowBuilder = dynamic(() => import("@/components/WorkflowBuilder"), { ssr: false, loading: () => <TableSkeleton rows={5} cols={3} /> });
const workflowChoice = (content: ConfigContent) => (content.settings as { workflow?: WorkflowChoice }).workflow ?? {};
const withWorkflow = (content: ConfigContent, workflow: WorkflowChoice): ConfigContent => ({ ...content, settings: { ...content.settings, workflow } });
const revisionOf = (detail: PermitTypeDetail) => {
  const source = detail.draft ?? detail.current;
  return source ? `${source.state}:${source.id}:${source.content_sha256}` : "empty";
};

function WorkflowTab({ content, disabled, onChange, openBuilder }: { content: ConfigContent; disabled: boolean; onChange: (c: ConfigContent) => void; openBuilder: () => void }) {
  const templates = useApi("workflow-templates", api.workflowTemplates);
  const choice = workflowChoice(content);
  const key = choice.template ?? DEFAULT_WORKFLOW;
  const chosen = templates.data?.find((t) => t.key === key);
  const queueNames = [...new Set((templates.data ?? []).flatMap((t) => t.steps.map((s) => s.queue).filter(Boolean) as string[]))];

  // Only what differs from the template is saved; nothing at all when it is the default and unchanged.
  function save(next: WorkflowChoice) {
    const agents = Object.fromEntries(Object.entries(next.agents ?? {}).filter(([, on]) => on === false));
    const base = templates.data?.find((t) => t.key === (next.template ?? DEFAULT_WORKFLOW));
    const queues = Object.fromEntries(Object.entries(next.queues ?? {}).filter(([id, q]) => q && base?.steps.find((s) => s.id === id)?.queue !== q));
    const out: WorkflowChoice = {
      ...((next.template ?? DEFAULT_WORKFLOW) !== DEFAULT_WORKFLOW ? { template: next.template } : {}),
      ...(Object.keys(agents).length ? { agents } : {}), ...(Object.keys(queues).length ? { queues } : {}),
    };
    const { workflow: _drop, ...rest } = content.settings as Record<string, unknown>;  // eslint-disable-line @typescript-eslint/no-unused-vars
    onChange({ ...content, settings: Object.keys(out).length ? { ...rest, workflow: out } : rest });
  }

  if (templates.error && !templates.data) return <LoadError what="the workflows" message={templates.error} onRetry={templates.reload} />;
  if (!templates.data) return <TableSkeleton rows={4} cols={3} />;
  return (
    <div className="wftab">
      <p className="helper" style={{ maxWidth: "64ch" }}>
        The workflow starts when the county accepts a submission into review. Queue membership is managed under Queues.
      </p>
      <div className="form-actions" style={{ marginTop: 12 }}>
        <button className="btn btn--tertiary" onClick={openBuilder}>Open builder</button>
        {choice.graph && <Tag tone="blue">Edited workflow · {choice.graph.nodes.length} steps</Tag>}
      </div>
      <label className="field" style={{ maxWidth: 420, marginTop: 16 }}>
        <span className="field__label">Workflow</span>
        <select className="select" disabled={disabled} value={key} onChange={(e) => {
          if (!choice.graph || window.confirm("Replace the edited workflow with this starter?")) save({ template: e.target.value });
        }}>
          {templates.data.map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
        </select>
        {chosen && <span className="helper">{choice.graph ? "Open the builder to change checks, queues, and dependencies." : chosen.description}</span>}
      </label>
      {chosen && !choice.graph && (
        <ul className="applist" style={{ marginTop: 24 }} aria-label="Steps">
          {chosen.steps.map((s) => (
            <li key={s.id} className="applist__item">
              <div className="applist__text">
                <span className="applist__name">{s.title}</span>
                <span className="applist__meta">{s.type === "agent" ? "Automatic check" : "A person"}</span>
              </div>
              {s.type === "agent" && s.agent && (
                <Checkbox label="On" checked={choice.agents?.[s.agent] !== false} onChange={() => !disabled && save({ ...choice, template: key, agents: { ...choice.agents, [s.agent!]: choice.agents?.[s.agent!] === false } })} />
              )}
              {s.type === "human" && (
                <label className="field wftab__queue">
                  <span className="field__label">Queue</span>
                  <input className="input" list="queue-names" disabled={disabled} value={choice.queues?.[s.id] ?? s.queue ?? ""}
                    onChange={(e) => save({ ...choice, template: key, queues: { ...choice.queues, [s.id]: e.target.value.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_") } })} />
                </label>
              )}
            </li>
          ))}
        </ul>
      )}
      <datalist id="queue-names">{queueNames.map((q) => <option key={q} value={q} />)}</datalist>
    </div>
  );
}

// ---------- the documents ----------

function SlotsEditor({ content, disabled, onChange }: { content: ConfigContent; disabled: boolean; onChange: (c: ConfigContent) => void }) {
  const form = content.form as unknown as FormDef;
  const fields = Object.entries(form.schema.properties ?? {}).filter(([, spec]) => spec.type !== "object").map(([name]) => name);
  const slots = content.slots;
  const put = (next: ConfigSlot[]) => onChange({ ...content, slots: next });
  const patch = (i: number, change: Partial<ConfigSlot>) => put(slots.map((s, j) => (j === i ? { ...s, ...change } : s)));
  const move = (i: number, d: number) => { const next = [...slots]; [next[i], next[i + d]] = [next[i + d], next[i]]; put(next); };
  const add = () => {
    let n = slots.length + 1;
    while (slots.some((s) => s.key === `document_${n}`)) n++;
    put([...slots, { key: `document_${n}`, label: "New document", kind: "other", multiple: true, required_if: false }]);
  };
  return (
    <>
      {slots.length === 0 && <Empty title="No document slots">Add the documents an application may upload.</Empty>}
      {slots.length > 0 && (
        <ol className="slotlist">
          {slots.map((s, i) => (
            <li key={i} className="slotrow" style={{ "--i": i } as React.CSSProperties}>
              <div className="slotrow__order">
                <button className="btn btn--icon" disabled={disabled || i === 0} aria-label={`Move ${s.label} up`} onClick={() => move(i, -1)}><ArrowUp size={16} aria-hidden /></button>
                <button className="btn btn--icon" disabled={disabled || i === slots.length - 1} aria-label={`Move ${s.label} down`} onClick={() => move(i, 1)}><ArrowDown size={16} aria-hidden /></button>
              </div>
              <div className="slotrow__main">
                <div className="slotrow__line">
                  <label className="field slotrow__label"><span className="field__label">Document</span>
                    <input className="input" disabled={disabled} value={s.label} onChange={(e) => patch(i, { label: e.target.value })} /></label>
                  <label className="field"><span className="field__label">Kind</span>
                    <select className="select" disabled={disabled} value={s.kind} onChange={(e) => patch(i, { kind: e.target.value as SlotKind })}>
                      {Object.entries(KINDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                    </select></label>
                </div>
                <label className="field"><span className="field__label">Help for the applicant (optional)</span>
                  <input className="input" disabled={disabled} value={s.help ?? ""} maxLength={500} onChange={(e) => patch(i, { help: e.target.value || undefined })} /></label>
                <div className="slotrow__line">
                  <div className="field slotrow__when"><span className="field__label">Required</span>
                    <RuleEditor form={form} fields={fields} rule={s.required_if} disabled={disabled} name={`When ${s.label} is required`} always={{ label: "Always required", value: true }}
                      never={{ label: "Optional" }} when="Required when an answer…" onChange={(rule) => patch(i, { required_if: rule ?? true })} /></div>
                  <label className="field"><span className="field__label">If it is missing</span>
                    <select className="select" disabled={disabled} value={s.if_missing ?? "blocked"} onChange={(e) => patch(i, { if_missing: e.target.value as "blocked" | "warning" })}>
                      <option value="blocked">Blocks the submission</option>
                      <option value="warning">Warns; a person can accept</option>
                    </select></label>
                </div>
                <div className="slotrow__foot">
                  <Checkbox label="Several files allowed" checked={s.multiple} disabled={disabled} onChange={() => patch(i, { multiple: !s.multiple })} />
                  <details className="slotrow__adv">
                    <summary>Key</summary>
                    <input className="input mono" disabled={disabled} value={s.key} aria-label={`Key of ${s.label}`} onChange={(e) => patch(i, { key: e.target.value })} />
                  </details>
                </div>
              </div>
              <button className="btn btn--icon" disabled={disabled} aria-label={`Remove ${s.label}`} onClick={() => put(slots.filter((_, j) => j !== i))}><TrashCan size={16} aria-hidden /></button>
            </li>
          ))}
        </ol>
      )}
      {!disabled && <div className="tools" style={{ marginTop: 16 }}><button className="btn btn--tertiary" onClick={add}>Add a document slot <Add size={16} aria-hidden /></button></div>}
      <p className="helper" style={{ marginTop: 8 }}>A condition reads the answers to the questions on the Form tab. A document&apos;s key is lower-case letters, digits and underscores.</p>
    </>
  );
}

// ---------- the form: the builder (or its JSON) on the left, a live preview on the right ----------

const errorKey = (e: ConfigProblem) => `${e.path}|${e.message}`;

function FormTab({ pkey, content, disabled, rev, answers, setAnswers, onChange }: {
  pkey: string; content: ConfigContent; disabled: boolean; rev: number; answers: Answers | null; setAnswers: (a: Answers) => void;
  onChange: (form: ConfigContent["form"]) => void;
}) {
  const form = content.form as unknown as FormDef;
  const current = useMemo(() => answers ?? (() => { try { return initialAnswers(form); } catch { return {}; } })(), [answers, form]);
  const [checked, setChecked] = useState(false);
  const [server, setServer] = useState<AnswersCheck | null>(null);
  const [formProblems, setFormProblems] = useState<{ message: string; errors: ConfigProblem[] } | null>(null);
  const [failure, setFailure] = useState("");
  const [busy, setBusy] = useState(false);
  const [focus, setFocus] = useState(0);
  const [mode, setMode] = useState<"build" | "json">("build");

  const client = useMemo<ConfigProblem[]>(() => { try { return validateAnswers(form, current); } catch { return []; } }, [form, current]);
  const shown = useMemo(() => {
    if (!checked) return [];
    const seen = new Set(client.map(errorKey));
    return [...client, ...(server?.errors ?? []).filter((e) => !seen.has(errorKey(e)))];
  }, [checked, client, server]);
  const differs = useMemo(() => {
    if (!server) return [];
    const a = new Set(client.map(errorKey)), b = new Set(server.errors.map(errorKey));
    return [...client.filter((e) => !b.has(errorKey(e))).map((e) => ({ who: "the browser", e })), ...server.errors.filter((e) => !a.has(errorKey(e))).map((e) => ({ who: "the server", e }))];
  }, [client, server]);

  const change = (next: Answers) => { setAnswers(next); setServer(null); };
  async function check() {
    setChecked(true);
    setBusy(true);
    setFailure("");
    setFormProblems(null);
    try { setServer(await api.validateAnswers(pkey, current, content.form)); }
    catch (e) {
      setServer(null);
      const err = e as ApiError;
      if (err.errors?.length) setFormProblems({ message: err.message, errors: err.errors }); else setFailure(err.message);
    }
    setBusy(false);
    setFocus((n) => n + 1);
  }

  return (
    <div className="formtab">
      <div className="formtab__edit">
        <Segmented label="How to edit the form" value={mode} onChange={setMode} options={[{ value: "build", label: "Builder" }, { value: "json", label: "JSON" }]} />
        {mode === "build"
          ? <FormBuilder key={rev} form={form} documents={content.slots} disabled={disabled} onChange={(next) => { setServer(null); onChange(next as unknown as ConfigContent["form"]); }} />
          : <JsonEditor key={`form${rev}`} label="Form: a JSON Schema of the answers (schema) and display hints (ui)" disabled={disabled} value={content.form}
              onChange={(v) => onChange(v as ConfigContent["form"])} />}
      </div>
      <aside className="formtab__preview" aria-label="Form preview">
        <div>
          <h2>Preview</h2>
          <p className="helper">The form as an applicant sees it. What you type here stays in this browser and is not saved.</p>
        </div>
        <FormRenderer form={form} answers={current} onChange={change} errors={shown} prefix="preview" focusSummary={focus} />
        <div className="formtab__bar">
          <button className="btn btn--primary" disabled={busy} onClick={check}>Check answers</button>
          <button className="btn btn--ghost" disabled={busy} onClick={() => { setAnswers(initialAnswers(form)); setChecked(false); setServer(null); setFormProblems(null); setFailure(""); }}>Reset answers</button>
        </div>
        {failure && <Notice tone="red" title="Could not check the answers">{failure}</Notice>}
        {formProblems && (
          <Notice tone="red" title={formProblems.message}>
            <ul className="problems">{formProblems.errors.map((p, i) => <li key={i}><span className="mono">{p.path || "form"}</span>: {p.message}</li>)}</ul>
          </Notice>
        )}
        {server && (server.ok
          ? <Notice tone="green" title="The server accepts these answers" />
          : <Notice tone="yellow" title={`The server found ${plural(server.errors.length, "problem")}`}>They are shown under the fields above.</Notice>)}
        {differs.length > 0 && (
          <Notice tone="red" title="The browser and the server disagree">
            <ul className="problems">{differs.map((d, i) => <li key={i}>Only {d.who} says <span className="mono">{d.e.path || "form"}</span>: {d.e.message}</li>)}</ul>
          </Notice>
        )}
      </aside>
    </div>
  );
}

// ---------- settings ----------

function SettingsTab({ content, disabled, rev, onChange }: { content: ConfigContent; disabled: boolean; rev: number; onChange: (c: ConfigContent) => void }) {
  const description = (content.settings as { description?: string }).description ?? "";
  // The box is refilled from the settings when they are edited as JSON.
  const [json, setJson] = useState(0);
  const describe = (text: string) => {
    const { description: _old, ...rest } = content.settings as Record<string, unknown>;  // eslint-disable-line @typescript-eslint/no-unused-vars
    setJson((n) => n + 1);
    onChange({ ...content, settings: text ? { ...rest, description: text } : rest });
  };
  return (
    <div className="ptsettings">
      <section className="frow">
        <div className="frow__head"><h2 className="frow__title">Public description</h2><p className="frow__help">One or two sentences under the permit type&apos;s name on your county&apos;s page, so people choose the right one.</p></div>
        <div className="frow__body">
          <label className="field">
            <span className="field__label">Description</span>
            <textarea className="textarea" rows={3} maxLength={300} disabled={disabled} value={description} onChange={(e) => describe(e.target.value)} />
            <span className="helper">{description.length} of 300 characters</span>
          </label>
          {description && <figure className="ptpreview"><figcaption>On the county page</figcaption><p className="ptpreview__name">Permit type</p><p>{description}</p></figure>}
        </div>
      </section>
      <section className="frow">
        <div className="frow__head"><h2 className="frow__title">Advanced</h2><p className="frow__help">All settings as stored. The review workflow has its own tab.</p></div>
        <div className="frow__body">
          <details className="advanced">
            <summary>Edit as JSON</summary>
            <JsonEditor key={`settings${rev}:${json}`} label="Settings (JSON)" disabled={disabled} value={content.settings} onChange={(v) => onChange({ ...content, settings: v })} />
          </details>
        </div>
      </section>
    </div>
  );
}

// ---------- versions and their difference ----------

type Line = { kind: "same" | "add" | "del"; text: string };

/** Line difference of two texts (longest common subsequence). */
function diffLines(a: string[], b: string[]): Line[] {
  const n = a.length, m = b.length;
  const t: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) t[i][j] = a[i] === b[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
  const out: Line[] = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) { out.push({ kind: "same", text: a[i] }); i++; j++; }
    else if (t[i + 1][j] >= t[i][j + 1]) out.push({ kind: "del", text: a[i++] });
    else out.push({ kind: "add", text: b[j++] });
  }
  while (i < n) out.push({ kind: "del", text: a[i++] });
  while (j < m) out.push({ kind: "add", text: b[j++] });
  return out;
}

function Diff({ from, to }: { from: ConfigContent; to: ConfigContent }) {
  const lines = useMemo(() => diffLines(JSON.stringify(from, null, 2).split("\n"), JSON.stringify(to, null, 2).split("\n")), [from, to]);
  const added = lines.filter((l) => l.kind === "add").length, removed = lines.filter((l) => l.kind === "del").length;
  if (!added && !removed) return <Notice tone="blue" title="No difference" />;
  const shown: (Line | { gap: number })[] = [];
  lines.forEach((l, i) => {
    const near = lines.slice(Math.max(0, i - 2), i + 3).some((x) => x.kind !== "same");
    if (l.kind !== "same" || near) shown.push(l);
    else if (shown.length && "gap" in shown[shown.length - 1]) (shown[shown.length - 1] as { gap: number }).gap++;
    else shown.push({ gap: 1 });
  });
  return (
    <>
      <p className="helper" style={{ marginBottom: 8 }}>{plural(added, "line")} added, {plural(removed, "line")} removed.</p>
      <pre className="diff" tabIndex={0} role="region" aria-label="Difference between the two versions">
        {shown.map((l, i) => "gap" in l
          ? <div key={i} className="diff__gap">… {plural(l.gap, "unchanged line")}</div>
          : <div key={i} className={`diff__line diff__line--${l.kind}`}><span aria-hidden>{l.kind === "add" ? "+" : l.kind === "del" ? "-" : " "}</span>{l.text}</div>)}
      </pre>
    </>
  );
}

function Versions({ detail, working }: { detail: PermitTypeDetail; working: ConfigContent }) {
  const numbers = detail.versions.map((v) => v.number);
  const [a, setA] = useState<string>(String(numbers[1] ?? numbers[0] ?? ""));
  const [b, setB] = useState<string>(String(numbers[0] ?? ""));
  const left = useApi(a && a !== "working" ? `permit-types/${detail.key}/v${a}` : null, () => api.configVersion(detail.key, Number(a)));
  const right = useApi(b && b !== "working" ? `permit-types/${detail.key}/v${b}` : null, () => api.configVersion(detail.key, Number(b)));
  const content = (v: string, res: typeof left) => (v === "working" ? working : res.data?.content);
  const from = content(a, left), to = content(b, right);
  const options = [...numbers.map((n) => ({ value: String(n), label: `Version ${n}` })), { value: "working", label: "Working copy" }];

  async function download(n: number) {
    const text = await api.exportVersion(detail.key, n);
    const url = URL.createObjectURL(new Blob([text], { type: "text/yaml" }));
    const link = Object.assign(document.createElement("a"), { href: url, download: `${detail.key}-v${n}.yaml` });
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <>
      {detail.versions.length === 0 ? <Empty title="Nothing published yet">Publish the draft to make version 1. Applications use the newest published version.</Empty> : (
        <div className="tablewrap">
          <table className="dt">
            <thead><tr><th>Version</th><th>Published</th><th>By</th><th>Used by applications</th><th className="shrink"><span className="sr-only">Export</span></th></tr></thead>
            <tbody>
              {detail.versions.map((v, i) => (
                <tr key={v.id} style={{ "--i": i } as React.CSSProperties}>
                  <td>Version {v.number} {detail.current?.number === v.number && <Tag tone="blue">Current</Tag>}<div className="helper mono">{v.content_sha256.slice(0, 12)}</div></td>
                  <td>{fmtDateTime(v.published_at)}</td>
                  <td>{v.published_by ?? <span className="muted">Unknown</span>}</td>
                  <td>{v.used_at ? `Since ${fmtDate(v.used_at)}` : <span className="muted">Not yet</span>}</td>
                  <td className="shrink"><button className="btn btn--ghost btn--sm" onClick={() => download(v.number)}>Export YAML <Download size={16} aria-hidden /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {options.length > 1 && (
        <section className="section">
          <div className="section__head"><h2 className="section__title">Compare</h2></div>
          <div className="tools">
            <label className="field" style={{ marginBottom: 0 }}><span className="field__label">From</span>
              <select className="select" value={a} onChange={(e) => setA(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>
            <label className="field" style={{ marginBottom: 0 }}><span className="field__label">To</span>
              <select className="select" value={b} onChange={(e) => setB(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>
          </div>
          {from && to ? <Diff from={from} to={to} /> : <TableSkeleton rows={4} cols={1} />}
        </section>
      )}
    </>
  );
}

// ---------- the page ----------

function PermitTypeView() {
  const { key } = useParams<{ key: string }>();
  const access = useApi("access", api.access);
  const actions = access.data?.actions ?? [];
  const read = actions.includes("config.read");
  const manage = actions.includes("config.manage");
  const detail = useApi(read ? `permit-types/${key}` : null, () => api.permitType(key));
  const { active } = useCounty();
  const canTest = manage && active?.role !== "platform";
  const tests = useApi(canTest ? `workflow-tests:${key}` : null, () => api.workflowTests(key));
  const [tab, setTab] = useUrlTab<Tab>(TABS);
  const [builder, setBuilder] = useState(false);
  const [content, setContent] = useState<ConfigContent | null>(null);
  const [revision, setRevision] = useState("empty");
  const [dirty, setDirty] = useState(false);
  const [rev, setRev] = useState(0);
  const [problems, setProblems] = useState<ConfigProblem[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [previewAnswers, setPreviewAnswers] = useState<Answers | null>(null);

  // The working copy starts as the draft, else the published version; a new answer from the server replaces it.
  const loaded = detail.data;
  useEffect(() => {
    if (!loaded || dirty) return;
    const source = loaded.draft ?? loaded.current;
    setContent(source ? clone(source.content) : null);
    setRevision(revisionOf(loaded));
    setRev((r) => r + 1);
    // A refresh must preserve the working copy and its base revision while there are edits.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded]);

  const edit = (next: ConfigContent) => { setContent(next); setDirty(true); setNotice(""); setProblems([]); setError(""); };
  function fail(e: unknown) {
    setProblems((e as ApiError).errors ?? []);
    setError((e as Error).message);
  }
  async function run(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    setError("");
    setProblems([]);
    setNotice("");
    try { await work(); invalidate("permit-types"); setNotice(message); } catch (e) { fail(e); }
    setBusy(false);
  }
  async function saveContent() {
    const saved = await api.saveDraft(key, content!, revision);
    setRevision(revisionOf(saved));
    setDirty(false);
    return saved;
  }
  const save = () => run(saveContent, "Draft saved.");
  const publish = () => run(async () => {
    const expected = dirty ? revisionOf(await saveContent()) : revision;
    try { await api.publish(key, expected); }
    catch (error) { if (dirty) invalidate("permit-types"); throw error; }
  }, "Published. Applications that start now use this version; ones already started keep theirs.");
  const discard = () => run(async () => { await api.discardDraft(key, revision); setDirty(false); }, "Draft discarded.");

  if (access.data && !read) {
    return (
      <div className="page dashpage">
        <PageHead title="Permit type" />
        <Notice tone="yellow" title="You cannot see the configuration." />
      </div>
    );
  }
  const d = detail.data;
  const hasDraft = !!d?.draft;
  const canPublish = manage && !!content && (dirty || hasDraft);
  // Testing is advisory (T11.5): Publish says when this working copy was last tested.
  const workingGraph = content ? workflowChoice(content).graph : undefined;
  const lastTest = tests.data?.find((t) => t.status === "done" && !!workingGraph && stableJson(t.graph) === stableJson(workingGraph));
  const testHint = !workingGraph || !canTest ? null
    : lastTest ? `Last tested on ${lastTest.project_name ?? "an application"} · ${fmtDateTime(lastTest.finished_at ?? lastTest.created_at)}`
      : "Not tested since your last change";

  return (
    <div className={`page dashpage${builder ? " dashpage--full" : tab === "form" ? " dashpage--wide" : ""}`}>
      <PageHead title={builder ? "Workflow builder" : d?.name ?? "Permit type"} docTitle={d ? `${d.name} · Permit types` : "Permit type"}
        sub={d ? (
          <>
            {builder ? d.name : <Link href="/settings/permit-types">Permit types</Link>} · <span className="mono">{d.key}</span> ·{" "}
            {d.current ? `Version ${d.current.number} is published` : "Nothing published yet"}
            {hasDraft && <> · <Tag tone="yellow">{dirty ? "Unsaved changes" : `Draft ${d.draft!.number}`}</Tag></>}
            {!hasDraft && dirty && <> · <Tag tone="yellow">Unsaved changes</Tag></>}
            {!d.active && <> · <Tag>Switched off</Tag></>}
          </>
        ) : undefined}
        actions={builder ? <>
          <button className="btn btn--tertiary" disabled={busy} onClick={() => setBuilder(false)}>Back to Review workflow</button>
          {testHint && <span className="helper">{testHint}</span>}
          {manage && <button className="btn btn--primary" disabled={busy || !dirty} onClick={save}>Save draft</button>}
        </> : manage && d ? (
          <>
            <button className="btn btn--ghost" disabled={busy} onClick={() => run(() => api.updatePermitType(key, { active: !d.active }), d.active ? "Switched off: no new applications." : "Accepting applications again.")}>
              {d.active ? "Switch off" : "Switch on"}
            </button>
            {hasDraft && <button className="btn btn--ghost" disabled={busy} onClick={discard}>Discard draft</button>}
            <button className="btn btn--tertiary" disabled={busy || !dirty} onClick={save}>Save draft</button>
            {testHint && canPublish && <span className="helper">{testHint}</span>}
            <button className="btn btn--primary" disabled={busy || !canPublish} onClick={publish}>Publish</button>
          </>
        ) : undefined} />

      {notice && <Notice tone="green" title={notice} />}
      {error && (
        <Notice tone="red" title={error}>
          {problems.length > 0 && <ul className="problems">{problems.map((p, i) => <li key={i}><span className="mono">{p.path || "content"}</span>: {p.message}</li>)}</ul>}
        </Notice>
      )}
      {!manage && access.data && <Notice tone="blue" title="Read only">Only county admins change permit types.</Notice>}
      {detail.error && !d && <LoadError what="this permit type" message={detail.error} onRetry={detail.reload} />}
      {(access.loading || detail.loading) && !d && <TableSkeleton rows={4} cols={4} />}

      {builder && d && content && <WorkflowBuilder key={key} permitKey={key} choice={workflowChoice(content)} disabled={!manage || busy}
        formFields={(content.form.schema.properties ?? {}) as Record<string, FieldSpec>} problems={problems} onChange={(choice) => edit(withWorkflow(content, choice))} canTest={canTest} />}
      {!builder && d && content && (
        <>
          <Tabs<Tab> label="Permit type" value={tab} onChange={setTab} options={[
            { value: "slots", label: `Documents (${content.slots.length})` }, { value: "form", label: "Form" }, { value: "workflow", label: "Review workflow" }, { value: "settings", label: "Settings" }, { value: "versions", label: `Versions (${d.versions.length})` }]} />
          <div style={{ marginTop: 24 }}>
            {tab === "slots" && <SlotsEditor content={content} disabled={!manage || busy} onChange={edit} />}
            {tab === "form" && (
              <FormTab pkey={key} content={content} disabled={!manage || busy} rev={rev} answers={previewAnswers} setAnswers={setPreviewAnswers}
                onChange={(form) => edit({ ...content, form })} />
            )}
            {tab === "workflow" && <WorkflowTab content={content} disabled={!manage || busy} onChange={edit} openBuilder={() => setBuilder(true)} />}
            {tab === "settings" && <SettingsTab content={content} disabled={!manage || busy} rev={rev} onChange={edit} />}
            {tab === "versions" && <Versions detail={d} working={content} />}
          </div>
        </>
      )}
      {d && !content && <Empty title="Nothing to show">This permit type has no draft and no published version.</Empty>}
    </div>
  );
}

export default function PermitTypePage() {
  return <Suspense fallback={<div className="page"><TableSkeleton rows={4} cols={4} /></div>}><PermitTypeView /></Suspense>;
}
