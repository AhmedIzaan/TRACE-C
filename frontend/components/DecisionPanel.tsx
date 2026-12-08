"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { Notice } from "@/components/ui";
import { api, type ApprovalInfo, type RoundInfo } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { useProjectData } from "@/lib/data";
import { plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

/** The two decisions that leave the county's hands: release the round's comments to the applicant (round.release) and approve the application (application.approve). They were on the Comments
 * page; they live on the Overview now, where the person sees the state of the whole review before taking either. Each shows only when it is the person's to take. */
export default function DecisionPanel({ id }: { id: string }) {
  const { project } = useProjectData();
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const lead = !!access.data?.actions.includes("round.release");
  const mayApprove = !!access.data?.actions.includes("application.approve");
  const round = useApi(`p:${id}:round`, () => api.roundInfo(id));
  const approval = useApi<ApprovalInfo | null>(`p:${id}:approval`, () => api.approval(id).catch(() => null));
  const check = useApi(mayApprove ? `p:${id}:approval-check` : null, () => api.approvalCheck(id));
  const [releasing, setReleasing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [approveError, setApproveError] = useState("");

  async function approve() {
    setApproving(true); setApproveError("");
    try { await api.approve(id); invalidate(`p:${id}:`); await approval.reload(); project.reload(); }
    catch (e) { setApproveError((e as Error).message); }
    finally { setApproving(false); }
  }

  return (
    <>
      {lead && round.data && (round.data.can_release || round.data.released) && (
        <section className="section decide" id="release" aria-labelledby="dc-release">
          <h2 id="dc-release" className="section__title">{round.data.released ? `Round ${round.data.round} sent` : `Release round ${round.data.round}`}</h2>
          {round.data.released
            ? <><p className="helper">This round was sent to the applicant. Its comments are fixed.</p>
                <div className="form-actions"><a className="btn btn--tertiary" href={api.reportUrl(id, round.data.round)} download>Download the corrections report (PDF)</a></div></>
            : (
              <>
                <p>{round.data.ready === 0 ? "No comments are ready to send. Write them on the Corrections page, or make one from a finding." : `${plural(round.data.ready, "comment")} will go to the applicant. Internal notes are never sent.`}</p>
                {round.data.open_steps.length > 0 && <Notice tone="yellow" title="A reviewer has not finished">Still open: {round.data.open_steps.join(", ")}. You can release anyway.</Notice>}
                <div className="form-actions"><button className="btn btn--primary" disabled={round.data.ready === 0} onClick={() => setReleasing(true)}>Release round to the applicant</button></div>
              </>
            )}
        </section>
      )}
      {approval.data && (
        <section className="section decide" aria-labelledby="dc-approved">
          <h2 id="dc-approved" className="section__title">Approved</h2>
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
        <section className="section decide" aria-labelledby="dc-approve">
          <h2 id="dc-approve" className="section__title">Approve</h2>
          {check.data.problems.length > 0
            ? <Notice tone="yellow" title="Not ready to approve">{check.data.problems.join(" ")}</Notice>
            : <p>Every discipline has passed and nothing is waiting to be sent. Approving stamps a copy of the drawing sets and locks the record.</p>}
          {approveError && <Notice tone="red" title="Not approved">{approveError}</Notice>}
          <div className="form-actions"><button className="btn btn--primary" disabled={approving || check.data.problems.length > 0} onClick={approve}>Approve and stamp</button></div>
        </section>
      )}
      {releasing && round.data && <ReleaseDialog info={round.data} id={id} onClose={() => setReleasing(false)} onDone={() => { setReleasing(false); invalidate(`p:${id}:`); round.reload(); project.reload(); }} />}
    </>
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
