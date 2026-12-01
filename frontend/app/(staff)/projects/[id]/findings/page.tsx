"use client";

import { ArrowRight, CheckmarkFilled, ErrorFilled, InformationFilled, WarningAltFilled } from "@/components/icons";
import Link from "next/link";
import { useMemo, useState } from "react";
import Modal from "@/components/Modal";
import { Checkbox, Empty, LoadError, Mono, Notice, PageHead, Segmented, TableSkeleton, Tag, TickNote } from "@/components/ui";
import { api } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { useProjectData } from "@/lib/data";
import { downloadCsv } from "@/lib/export";
import ActionMenu, { type Action } from "@/components/ActionMenu";
import EvidenceThumb from "@/components/EvidenceThumb";
import { agentLabel, Finding } from "@/lib/findings";
import { plural } from "@/lib/format";
import { usePublishQueue } from "@/lib/queue";
import { rowKeys, TRIAGE_OPTIONS, useTriage } from "@/lib/rows";
import { useViewer } from "@/lib/viewer";

export default function FindingsPage() {
  const { id, project, findings, findingsApi, comments, steps, checked, toggleChecked, pageById } = useProjectData();
  const viewer = useViewer();
  const [agent, setAgent] = useState<string>("all");
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const canDecide = !!access.data?.actions.includes("finding.decide");
  const canComment = !!access.data?.actions.includes("comment.write");
  const commented = new Set((comments.data ?? []).filter((c) => c.finding_fingerprint).map((c) => `${c.finding_agent}:${c.finding_fingerprint}`));
  const [making, setMaking] = useState("");
  async function makeComment(f: Finding) {
    setMaking(f.id);
    try { await api.addComment(id, { finding_id: f.rowId }); await comments.reload(); } catch { /* the Comments page shows the reason on retry */ } finally { setMaking(""); }
  }
  const [dialog, setDialog] = useState<{ f: Finding; kind: "edited" | "dismissed" } | null>(null);

  const ofKind = useMemo(() => findings.filter((f) => agent === "all" || f.agent === agent), [findings, agent]);
  const { mode, setMode, shown, counts } = useTriage(ofKind, (f) => f.id, () => true, checked);
  const agents = [...new Set(findings.map((f) => f.agent))];
  const labelOfAgent = new Map(findings.map((f) => [f.agent, f.agentLabel]));

  const base = `/projects/${id}`;
  const loading = findingsApi.loading && !findingsApi.data;
  const ran = steps.some((s) => s.status === "done");
  const total = findings.length;
  const doneAll = findings.filter((f) => checked.has(f.id)).length;
  const first = findings.find((f) => !checked.has(f.id) && f.pageId);

  usePublishQueue(shown.flatMap((f) => (f.pageId ? [{ id: f.id, pageId: f.pageId, focus: f.focus, exact: true }] : [])));
  const open = (f: Finding) => { if (f.pageId) viewer.open(f.pageId, { focus: f.focus }); };

  const exportChecked = () => downloadCsv("checked-findings.csv", [
    ["Source", "Status", "Finding", "Where"],
    ...findings.filter((f) => checked.has(f.id)).map((f) => [f.agentLabel, f.status, f.sentence, f.where]),
  ]);

  return (
    <div className="page">
      <PageHead title="Findings" docTitle={project.data?.name ? `${project.data.name} findings` : "Findings"}
        sub={project.data ? `${project.data.name}. Everything the system could not confirm, from the drawings, the reports and the seals. Open one to see it boxed on the sheet.` : undefined} />

      {loading && <TableSkeleton rows={8} cols={4} />}
      {findingsApi.error && !findingsApi.data && <LoadError what="findings" message={findingsApi.error} onRetry={findingsApi.reload} />}

      {!loading && !ran && (
        <Empty title="Nothing has been extracted yet"
          action={<Link className="btn btn--primary" href={`${base}/setup`}>Upload files and run extraction <ArrowRight size={16} aria-hidden /></Link>}>
          Findings appear here once the sheets and reports have been read.
        </Empty>
      )}

      {!loading && ran && (
        <>
          {total > 0 && (
            <div className="startbar">
              <div className="startbar__text">
                <span><b>{total - doneAll}</b> of {total} left to check</span>
                <div className="progress" data-seg={total <= 60 ? "true" : undefined} style={{ "--n": total } as React.CSSProperties} role="progressbar" aria-label="Review progress" aria-valuemin={0} aria-valuemax={total} aria-valuenow={doneAll}>
                  <i style={{ transform: `scaleX(${doneAll / total})` }} />
                </div>
              </div>
              {first && <button className="btn btn--primary" onClick={() => open(first)}>{doneAll ? "Continue reviewing" : "Start reviewing"} <ArrowRight size={16} aria-hidden /></button>}
            </div>
          )}

          {total === 0 ? (
            <Empty title="Nothing to check">The reports agree with the drawings, every reference lands, and no seal has expired.</Empty>
          ) : (
            <>
              <div className="tools">
                <Segmented label="Show" value={mode} onChange={setMode} options={TRIAGE_OPTIONS(counts)} />
                <select className="select" style={{ width: 220 }} aria-label="Source" value={agent} onChange={(e) => setAgent(e.target.value)}>
                  <option value="all">All sources</option>
                  {agents.map((a) => <option key={a} value={a}>{labelOfAgent.get(a) ?? agentLabel(a)} ({findings.filter((f) => f.agent === a).length})</option>)}
                </select>
                <span className="count-line" aria-live="polite">{plural(shown.length, "finding")}</span>
              </div>
              <TickNote count={doneAll} onExport={exportChecked} />

              {shown.length === 0 ? (
                <Empty scene={mode === "todo" ? "done" : "search"} title={mode === "todo" ? "Every finding is checked" : "Nothing to show"}>
                  {mode === "todo" ? "Switch to Checked to review your ticks." : "Nothing matches this view."}
                </Empty>
              ) : (
                <div className="tablewrap" onKeyDown={rowKeys}>
                  <table className="dt dt--findings">
                    <thead>
                      <tr>
                        <th className="shrink"><span className="sr-only">Checked</span></th>
                        <th>Finding</th>
                        <th className="shrink" data-col="low"><span className="sr-only">Evidence</span></th>
                        <th className="shrink hide-narrow">Where</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((f, i) => {
                        const done = checked.has(f.id);
                        const sentence = f.decision?.decision === "edited" && f.decision.edited_sentence ? f.decision.edited_sentence : f.sentence;
                        const drafted = commented.has(`${f.agent}:${f.id}`);
                        const menu: Action[] = canDecide ? [{ label: "Edit wording", onSelect: () => setDialog({ f, kind: "edited" }) }, { label: "Dismiss", onSelect: () => setDialog({ f, kind: "dismissed" }) }] : [];
                        return (
                          <tr key={f.id} data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties} data-done={done}
                            aria-current={f.pageId && viewer.focus === f.focus && viewer.pageId === f.pageId ? "true" : undefined}
                            onClick={() => open(f)}>
                            <td className="shrink keep"><Checkbox hideLabel label={f.where ? `Mark finding on ${f.where} as checked` : "Mark finding as checked"} checked={done} onChange={() => toggleChecked(f.id)} /></td>
                            <td className="fcell">
                              <span className="sev" data-tone={f.tone}><i aria-hidden />{f.status}</span>
                              <Clamp text={sentence} decision={f.decision?.decision} />
                              {f.decided && f.decision && (
                                <div className="helper">
                                  {f.decision.decision === "confirmed" ? "Confirmed" : f.decision.decision === "edited" ? "Edited (the checker said: " + f.sentence + ")" : "Dismissed"}
                                  {f.decision.by_name ? ` by ${f.decision.by_name}` : ""}, {fmtDateTime(f.decision.at)}{f.decision.reason ? `. ${f.decision.reason}` : ""}
                                </div>
                              )}
                              {f.sub && <div className="helper">{f.sub}</div>}
                              <div className="fcell__acts">
                                {canDecide && canComment && f.decision?.decision !== "dismissed" && (drafted
                                  ? <Tag tone="green">Comment drafted</Tag>
                                  : <button className="btn btn--tertiary btn--sm" disabled={making === f.id} onClick={(e) => { e.stopPropagation(); makeComment(f); }}>Make comment</button>)}
                                <ActionMenu label={`More actions for the finding on ${f.where || "this page"}`} actions={menu} />
                                <Also items={f.also} onOpen={(a) => viewer.open(a.pageId, { focus: a.focus })} />
                              </div>
                            </td>
                            <td className="shrink thumbcell" data-col="low">{f.pageId && <EvidenceThumb page={pageById.get(f.pageId)} box={f.evidence.find((e) => e.page_id === f.pageId && e.box)?.box ?? null} width={160} height={100} />}</td>
                            <td className="shrink hide-narrow"><div className="wcell">{f.where && <Mono>{f.where}</Mono>}<span className="muted">{f.agentLabel}</span></div></td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
          {dialog && <DecideDialog f={dialog.f} kind={dialog.kind} onClose={() => setDialog(null)} onDone={() => { setDialog(null); findingsApi.reload(); }} />}
          {total > 0 && doneAll === total && (
            <p className="helper" style={{ marginTop: 16 }}><CheckmarkFilled size={16} aria-hidden style={{ verticalAlign: "-3px", fill: "var(--green)" }} /> Every finding is ticked.</p>
          )}
        </>
      )}
    </div>
  );
}


/** Edit a finding's wording or dismiss it (T6.2): the new sentence, or the reason, is kept with who decided and when; the checker's own sentence is never changed. */
function DecideDialog({ f, kind, onClose, onDone }: { f: Finding; kind: "edited" | "dismissed"; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState(kind === "edited" ? (f.decision?.edited_sentence ?? f.sentence) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ok = text.trim().length >= 3;
  async function save() {
    setBusy(true); setError("");
    try {
      await api.decideFinding(f.rowId, kind === "edited" ? { decision: "edited", edited_sentence: text.trim() } : { decision: "dismissed", reason: text.trim() });
      onDone();
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <Modal title={kind === "edited" ? "Edit the wording" : "Dismiss this finding"} onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>Cancel</button><button className="btn btn--primary" disabled={!ok || busy} onClick={save}>{kind === "edited" ? "Save wording" : "Dismiss"}</button></>}>
      <p className="helper" style={{ marginBottom: 12 }}>{f.sentence}</p>
      <label className="field">
        <span className="field__label">{kind === "edited" ? "What the applicant should read instead" : "Why is this not a problem?"}</span>
        <textarea className="textarea" rows={4} maxLength={kind === "edited" ? 500 : 1000} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
      </label>
      {error && <Notice tone="red" title="Not saved">{error}</Notice>}
    </Modal>
  );
}

/** A long sentence shows four lines and a Show more; a short one shows whole. The state is the row's own. */
function Clamp({ text, decision }: { text: string; decision?: string }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 230;
  return (
    <div className="finding" data-decision={decision}>
      <span className={long && !open ? "finding__text finding__text--clamp" : "finding__text"}>{text}</span>
      {long && <button type="button" className="link-btn finding__more" aria-expanded={open} onClick={(e) => { e.stopPropagation(); setOpen((o) => !o); }}>{open ? "Show less" : "Show more"}</button>}
    </div>
  );
}

/** The other places to look at: the first two, the rest behind "+n more". */
function Also({ items, onOpen }: { items: Finding["also"]; onOpen: (a: Finding["also"][number]) => void }) {
  const [all, setAll] = useState(false);
  const list = all ? items : items.slice(0, 2);
  return (
    <>
      {list.map((a, k) => <button key={k} type="button" className="btn btn--ghost btn--sm" onClick={(e) => { e.stopPropagation(); onOpen(a); }}>{a.label}</button>)}
      {!all && items.length > 2 && <button type="button" className="btn btn--ghost btn--sm" onClick={(e) => { e.stopPropagation(); setAll(true); }}>+{items.length - 2} more</button>}
    </>
  );
}
