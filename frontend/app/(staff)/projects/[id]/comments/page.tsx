"use client";

import { useEffect, useState } from "react";
import Modal from "@/components/Modal";
import { Empty, LoadError, Notice, PageHead, Skeleton, Tag } from "@/components/ui";
import { api, ApiError, type ApprovalInfo, type CommentRevision, type CommentRow, type RoundInfo } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { invalidate, useApi } from "@/lib/useApi";
import { fmtDateTime, plural } from "@/lib/format";
import { useProjectData } from "@/lib/data";
import { useViewer } from "@/lib/viewer";

/** Comments and internal notes (T6.3, I1, I11): what the county will tell the applicant (sent when the round is released) and what stays among staff. */
export default function CommentsPage() {
  const { id, comments, project } = useProjectData();
  const viewer = useViewer();
  const [kind, setKind] = useState<"comment" | "note">("comment");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<CommentRow | null>(null);
  const [history, setHistory] = useState<CommentRow | null>(null);
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const lead = !!access.data?.actions.includes("round.release");
  const mayApprove = !!access.data?.actions.includes("application.approve");
  const check = useApi(mayApprove ? `p:${id}:approval-check` : null, () => api.approvalCheck(id));
  const approval = useApi<ApprovalInfo | null>(`p:${id}:approval`, () => api.approval(id).catch(() => null));
  const [approving, setApproving] = useState(false);
  const [approveError, setApproveError] = useState("");
  const round = useApi(`p:${id}:round`, () => api.roundInfo(id));
  const [releasing, setReleasing] = useState(false);
  const library = useApi("templates:", () => api.commentTemplates().catch(() => []));
  const [templateId, setTemplateId] = useState("");
  const rows = comments.data ?? [];
  const sent = rows.filter((c) => c.kind === "comment");
  const notes = rows.filter((c) => c.kind === "note");

  async function add() {
    setBusy(true); setError("");
    try { await api.addComment(id, { kind, body: text.trim() || undefined, template_id: templateId || undefined }); setText(""); setTemplateId(""); await comments.reload(); round.reload(); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function toggleClosed(c: CommentRow) {
    setError("");
    try { await (c.resolved_at ? api.reopenComment(c.id) : api.resolveComment(c.id)); await comments.reload(); round.reload(); } catch (e) { setError((e as Error).message); }
  }
  async function withdraw(c: CommentRow) {
    setError("");
    try { await api.withdrawComment(c.id); await comments.reload(); round.reload(); } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="page" style={{ maxWidth: 880 }}>
      <PageHead title="Comments" docTitle={project.data?.name ? `${project.data.name} comments` : "Comments"}
        sub="A comment goes to the applicant when the round is released. An internal note stays with the county and is never sent. Make a comment from a finding on the Findings page." />
      {comments.error && !comments.data && <LoadError what="the comments" message={comments.error} onRetry={comments.reload} />}
      {error && <Notice tone="red" title="That did not go through">{error}</Notice>}

      <section className="section" style={{ marginTop: 0 }} aria-labelledby="cm-add">
        <h2 id="cm-add" className="section__title">Write one</h2>
        <div className="cm__add">
          <select className="select" aria-label="Kind" style={{ width: 220 }} value={kind} onChange={(e) => setKind(e.target.value as "comment" | "note")}>
            <option value="comment">Comment to the applicant</option>
            <option value="note">Internal note</option>
          </select>
          {kind === "comment" && (library.data?.length ?? 0) > 0 && (
            <select className="select" aria-label="Start from a standard comment" style={{ maxWidth: 420 }} value={templateId}
              onChange={(e) => { setTemplateId(e.target.value); const t = library.data?.find((x) => x.id === e.target.value); if (t) setText(t.body); }}>
              <option value="">Start from a standard comment…</option>
              {library.data!.map((t) => <option key={t.id} value={t.id}>{t.title}{t.section ? ` (${t.code} ${t.section})` : ""}</option>)}
            </select>
          )}
          <textarea className="textarea" rows={3} maxLength={2000} aria-label="Text" placeholder={kind === "note" ? "A note for the county only" : "What the applicant should fix or answer"} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="form-actions"><button className="btn btn--primary" disabled={busy || !text.trim()} onClick={add}>{kind === "note" ? "Add note" : "Add comment"}</button></div>
        </div>
      </section>

      {lead && round.data && (round.data.can_release || round.data.released) && (
        <section className="section" aria-labelledby="cm-release">
          <h2 id="cm-release" className="section__title">Round {round.data.round}</h2>
          {round.data.released
            ? <><p className="helper">This round was sent to the applicant. The comments below are fixed.</p>
                <div className="form-actions"><a className="btn btn--tertiary" href={api.reportUrl(id, round.data.round)} download>Download the corrections report (PDF)</a></div></>
            : (
              <>
                <p className="helper">{round.data.ready === 0 ? "No comments are ready to send." : `${plural(round.data.ready, "comment")} will go to the applicant. Internal notes are never sent.`}</p>
                {round.data.open_steps.length > 0 && <Notice tone="yellow" title="A reviewer has not finished">Still open: {round.data.open_steps.join(", ")}. You can release anyway.</Notice>}
                <div className="form-actions"><button className="btn btn--primary" disabled={round.data.ready === 0} onClick={() => setReleasing(true)}>Release round to the applicant</button></div>
              </>
            )}
        </section>
      )}
      {approval.data && (
        <section className="section" aria-labelledby="cm-approved">
          <h2 id="cm-approved" className="section__title">Approved</h2>
          <p className="helper">Approved {approval.data.approved_by_name ? `by ${approval.data.approved_by_name} ` : ""}on {approval.data.stamp.date}. The record is locked.</p>
          <ul className="applist">
            {approval.data.files.map((f) => (
              <li key={f.n} className="applist__item">
                <div className="applist__text"><span className="applist__name">{f.name}</span><span className="applist__meta">Stamped copy · {plural(f.pages, "page")}</span></div>
                <a className="btn btn--tertiary btn--sm" href={api.approvalFileUrl(id, f.n)} download>Download</a>
              </li>
            ))}
          </ul>
        </section>
      )}
      {mayApprove && !approval.data && check.data?.state === "in_review" && (
        <section className="section" aria-labelledby="cm-approve">
          <h2 id="cm-approve" className="section__title">Approve</h2>
          {check.data.problems.length > 0
            ? <Notice tone="yellow" title="Not ready to approve">{check.data.problems.join(" ")}</Notice>
            : <p className="helper">Every discipline has passed and nothing is waiting to be sent. Approving stamps a copy of the drawing sets and locks the record.</p>}
          {approveError && <Notice tone="red" title="Not approved">{approveError}</Notice>}
          <div className="form-actions"><button className="btn btn--primary" disabled={approving || check.data.problems.length > 0}
            onClick={async () => { setApproving(true); setApproveError(""); try { await api.approve(id); invalidate(`p:${id}:`); await approval.reload(); project.reload(); } catch (e) { setApproveError((e as Error).message); } finally { setApproving(false); } }}>Approve and stamp</button></div>
        </section>
      )}
      {releasing && round.data && <ReleaseDialog info={round.data} id={id} onClose={() => setReleasing(false)} onDone={() => { setReleasing(false); invalidate(`p:${id}:`); round.reload(); project.reload(); }} />}

      {!comments.data && !comments.error && <Skeleton h={120} />}
      {comments.data && (
        <>
          <List title="To the applicant" aside="Sent when the round is released." rows={sent} open={(c) => c.evidence.find((e) => e.page_id) && viewer.open(c.evidence.find((e) => e.page_id)!.page_id!, { focus: null })}
            onEdit={setEditing} onWithdraw={withdraw} onHistory={setHistory} onClose={toggleClosed} empty="No comments yet." />
          <List title="Internal notes" aside="Staff only. Never sent." rows={notes} open={() => {}} onEdit={setEditing} onWithdraw={withdraw} onHistory={setHistory} empty="No notes yet." />
        </>
      )}
      {editing && <EditDialog c={editing} onClose={() => setEditing(null)} onDone={() => { setEditing(null); comments.reload(); }} />}
      {history && <HistoryDialog c={history} onClose={() => setHistory(null)} />}
    </div>
  );
}

function List({ title, aside, rows, empty, open, onEdit, onWithdraw, onHistory, onClose }: {
  title: string; aside: string; rows: CommentRow[]; empty: string; open: (c: CommentRow) => unknown;
  onEdit: (c: CommentRow) => void; onWithdraw: (c: CommentRow) => void; onHistory: (c: CommentRow) => void; onClose?: (c: CommentRow) => void;
}) {
  return (
    <section className="section" aria-labelledby={`cm-${title}`}>
      <div className="section__head"><h2 id={`cm-${title}`} className="section__title">{title}</h2><span className="section__aside">{aside} {plural(rows.length, "item")}</span></div>
      {rows.length === 0 ? <Empty title={empty} /> : (
        <ul className="applist">
          {rows.map((c) => (
            <li key={c.id} className="applist__item cm__item">
              <div className="applist__text">
                <span className="cm__body" style={c.resolved_at ? { color: "var(--ink-muted)", textDecoration: "line-through" } : undefined}>{c.body}</span>
                <span className="applist__meta">
                  {c.author_name ?? "Someone"} · {fmtDateTime(c.created_at)}{c.row_version > 1 ? ` · edited ${c.row_version - 1} time${c.row_version > 2 ? "s" : ""}` : ""}
                </span>
                {c.answer && <span className="cm__answer"><strong>The applicant answered:</strong> {c.answer.body}</span>}
                {(c.carried_from || c.may_be_resolved || c.resolved_at) && (
                  <span className="rowflags">
                    {c.carried_from && <Tag>Carried from round {c.round - 1}</Tag>}
                    {c.may_be_resolved && !c.resolved_at && <Tag tone="yellow">May be resolved: the checks no longer find it</Tag>}
                    {c.resolved_at && <Tag tone="green">Closed</Tag>}
                  </span>
                )}
                {(c.finding_agent || c.code_ref) && (
                  <span className="rowflags">
                    {c.finding_agent && <Tag>From a finding</Tag>}
                    {c.code_ref?.section && <Tag tone="blue">{[c.code_ref.code, c.code_ref.edition, c.code_ref.section].filter(Boolean).join(" ")}</Tag>}
                    {c.evidence.some((e) => e.page_id) && <button className="btn btn--ghost btn--sm" onClick={() => open(c)}>Show on the sheet</button>}
                  </span>
                )}
              </div>
              <div className="cm__actions">
                {c.released_at ? <Tag tone="green">Sent</Tag> : (
                  <>
                    {onClose && c.carried_from && <button className="btn btn--ghost btn--sm" onClick={() => onClose(c)}>{c.resolved_at ? "Reopen" : "Close it"}</button>}
                    <button className="btn btn--ghost btn--sm" onClick={() => onEdit(c)}>Edit</button>
                    <button className="btn btn--ghost btn--sm" onClick={() => onWithdraw(c)}>Withdraw</button>
                  </>
                )}
                {c.row_version > 1 && <button className="btn btn--ghost btn--sm" onClick={() => onHistory(c)}>History</button>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function EditDialog({ c, onClose, onDone }: { c: CommentRow; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState(c.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState(false);
  async function save() {
    setBusy(true); setError("");
    try { await api.editComment(c.id, text.trim(), c.row_version); onDone(); }
    catch (e) { setConflict((e as ApiError).status === 409 && /changed/i.test((e as Error).message)); setError((e as Error).message); setBusy(false); }
  }
  return (
    <Modal title={c.kind === "note" ? "Edit the note" : "Edit the comment"} onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>{conflict ? "Close" : "Cancel"}</button>{!conflict && <button className="btn btn--primary" disabled={busy || !text.trim() || text.trim() === c.body} onClick={save}>Save</button>}</>}>
      <label className="field"><span className="field__label">Text</span><textarea className="textarea" rows={5} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} autoFocus /></label>
      {error && <Notice tone="red" title={conflict ? "Someone else changed it" : "Not saved"}>{error}</Notice>}
    </Modal>
  );
}

function HistoryDialog({ c, onClose }: { c: CommentRow; onClose: () => void }) {
  const [revs, setRevs] = useState<CommentRevision[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.commentRevisions(c.id).then(setRevs, (e) => setError((e as Error).message)); }, [c.id]);
  return (
    <Modal title="Every wording" onClose={onClose} footer={<button className="btn btn--primary" onClick={onClose}>Close</button>}>
      {error && <Notice tone="red" title="Could not load">{error}</Notice>}
      {!revs && !error && <Skeleton h={80} />}
      {revs && <ol className="timeline">{revs.map((r) => (
        <li key={r.row_version} className="timeline__item"><span className="timeline__what">{r.body}<span className="applist__meta" style={{ display: "block" }}>{r.edited_by_name ?? "Someone"} · {fmtDateTime(r.at)}</span></span></li>
      ))}</ol>}
    </Modal>
  );
}


function ReleaseDialog({ info, id, onClose, onDone }: { info: RoundInfo; id: string; onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function go() {
    setBusy(true); setError("");
    try { await api.releaseRound(id, info.open_steps.length > 0); onDone(); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <Modal title="Release this round?" onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>Cancel</button><button className="btn btn--primary" disabled={busy} onClick={go}>Send {plural(info.ready, "comment")}</button></>}>
      <p>The applicant is emailed and can read {plural(info.ready, "comment")}. The application moves to &ldquo;corrections requested&rdquo; and the comments can no longer be edited.</p>
      {info.open_steps.length > 0 && <Notice tone="yellow" title="Open steps are cancelled">{info.open_steps.join(", ")} will be cancelled.</Notice>}
      {error && <Notice tone="red" title="Not sent">{error}</Notice>}
    </Modal>
  );
}
