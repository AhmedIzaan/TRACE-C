"use client";

import { ArrowRight, Checkmark } from "@/components/icons";
import Link from "next/link";
import DecisionPanel from "@/components/DecisionPanel";
import IntakeDecision from "@/components/IntakeDecision";
import { LoadError, PageHead, Skeleton, Tag } from "@/components/ui";
import { api, STAFF_STATE, type ApplicationState } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { fmtDate, plural } from "@/lib/format";
import { useApi } from "@/lib/useApi";

type Status = "done" | "current" | "attention" | "todo";
type Step = { key: string; title: string; status: Status; detail: React.ReactNode; to?: { href: string; label: string } };

const BEFORE_REVIEW: ApplicationState[] = ["draft", "submitted", "processing", "resubmitted", "intake", "returned"];

/** The first page of a project: where this application stands, in review order, and what to do next. The decisions (release a round, approve) are taken here, below the steps. */
export default function Overview() {
  const { id, project, findings, checked, comments, steps } = useProjectData();
  const round = useApi(`p:${id}:round`, () => api.roundInfo(id));
  const p = project.data;
  const state = p?.state;
  const base = `/projects/${id}`;

  if (project.error && !p) return <div className="page"><LoadError what="the application" message={project.error} onRetry={project.reload} /></div>;
  if (!p || !state) return <div className="page dashpage"><Skeleton h={32} w="40%" /><Skeleton h={180} style={{ marginTop: 24 }} /></div>;

  const total = findings.length;
  const left = findings.filter((f) => !checked.has(f.id)).length;
  const ran = steps.some((s) => s.key === "agents" && s.status === "done");
  const inReview = state === "in_review";
  const afterReview = state === "corrections_sent" || state === "approved";
  const ready = round.data?.ready ?? comments.data?.filter((c) => c.kind === "comment").length ?? 0;
  const sentRound = (round.data?.round ?? 1) - (round.data?.released ? 0 : 1);

  const intake: Step = state === "intake"
    ? { key: "intake", title: "Intake", status: "current", detail: "Waiting for your decision, above: accept into review, or return to the applicant." }
    : state === "returned"
      ? { key: "intake", title: "Intake", status: "attention", detail: "Returned to the applicant. It comes back when they resubmit.", to: { href: `${base}/intake`, label: "See what was asked" } }
      : BEFORE_REVIEW.includes(state)
        ? { key: "intake", title: "Intake", status: "current", detail: "The files are being read and checked.", to: { href: `${base}/setup`, label: "See processing" } }
        : { key: "intake", title: "Intake", status: "done", detail: "Accepted into review.", to: { href: `${base}/intake`, label: "See the intake checks" } };

  const reviewStep: Step = BEFORE_REVIEW.includes(state)
    ? { key: "findings", title: "Findings", status: "todo", detail: "Starts after intake." }
    : !ran && total === 0
      ? { key: "findings", title: "Findings", status: "current", detail: "The checks have not run yet.", to: { href: `${base}/setup`, label: "Run the checks" } }
      : left === 0 && total > 0 || afterReview
        ? { key: "findings", title: "Findings", status: "done", detail: total === 0 ? "No findings." : `${plural(total, "finding")}, all checked.`, to: { href: `${base}/findings`, label: "See the findings" } }
        : { key: "findings", title: "Findings", status: "current",
            detail: total === 0 ? "No findings to check." : <>{left} of {total} left to check<span className="progress" data-seg={total <= 60 ? "true" : undefined} style={{ "--n": total } as React.CSSProperties} aria-hidden><i style={{ transform: `scaleX(${(total - left) / total})` }} /></span></>,
            to: { href: `${base}/findings`, label: left === total ? "Start reviewing" : "Continue reviewing" } };

  const corrections: Step = BEFORE_REVIEW.includes(state)
    ? { key: "corrections", title: "Corrections", status: "todo", detail: "Comments for the applicant are written here once the review starts." }
    : state === "corrections_sent" || (round.data?.released && state !== "in_review")
      ? { key: "corrections", title: "Corrections", status: "done", detail: `Round ${round.data?.released ? round.data.round : Math.max(1, sentRound)} sent to the applicant.`, to: { href: `${base}/comments`, label: "See the comments" } }
      : { key: "corrections", title: "Corrections", status: inReview && reviewStep.status === "done" ? "current" : "todo",
          detail: ready === 0 ? "No comments yet. Make one from a finding, or write one." : `${plural(ready, "comment")} ready to send.`, to: { href: `${base}/comments`, label: ready === 0 ? "Write a comment" : "Edit the comments" } };

  const decision: Step = state === "approved"
    ? { key: "decision", title: "Decision", status: "done", detail: "Approved. The record is locked." }
    : state === "corrections_sent"
      ? { key: "decision", title: "Decision", status: "attention", detail: "Waiting for the applicant's corrected set." }
      : inReview
        ? { key: "decision", title: "Decision", status: reviewStep.status === "done" ? "current" : "todo", detail: "Release the round to the applicant, or approve, below." }
        : { key: "decision", title: "Decision", status: "todo", detail: "Release a round or approve once the review is done." };

  const list = [intake, reviewStep, corrections, decision];
  const facts: [string, React.ReactNode][] = [
    ["Record number", p.record_number ? <span className="mono">{p.record_number}</span> : "–"],
    ["Permit type", p.permit_type || "–"],
    ["Site", p.address || "–"],
    ["Applicant", p.applicant_name || "–"],
    ["Submission", p.submission_type === "resubmittal" ? `Resubmittal, cycle ${p.cycle}` : "Initial"],
    ["Opened", fmtDate(p.created_at)],
  ];

  return (
    <div className="page dashpage">
      <PageHead title={p.name} docTitle={`${p.name} overview`}
        sub={<><Tag tone={state === "approved" ? "green" : state === "corrections_sent" || state === "returned" ? "yellow" : state === "intake" ? "blue" : "gray"}>{STAFF_STATE[state]}</Tag>{p.priority === "expedited" && <> <Tag tone="red">Expedited</Tag></>}{p.processing_failed && <> <Tag tone="red">Processing failed</Tag></>}</>} />
      <dl className="ovfacts">
        {facts.filter(([, v]) => v !== "–").map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>

      {state === "intake" && (
        <section className="panel nextup-intake" aria-labelledby="ov-intake">
          <div className="panel__head"><h2 id="ov-intake" className="panel__title">This application is waiting for your decision</h2><Link href={`${base}/intake`} className="textlink">See the intake checks <ArrowRight size={16} aria-hidden /></Link></div>
          <p className="helper">{p.intake.status === "blocked" ? "Something it needs cannot be used." : p.intake.status === "warnings" ? "It has warnings to look at." : "The checks found nothing blocking."} You decide: accept it into review, or send it back with what to fix.</p>
          <IntakeDecision />
        </section>
      )}

      <section className="section" aria-labelledby="ov-steps">
        <h2 id="ov-steps" className="section__title">The review, step by step</h2>
        <ol className="ovsteps">
          {list.map((s) => (
            <li key={s.key} className="ovstep" data-status={s.status} aria-current={s.status === "current" || s.status === "attention" ? "step" : undefined}>
              <span className="journey__node" data-status={s.status === "attention" ? "current" : s.status} aria-hidden>{s.status === "done" ? <Checkmark size={16} /> : null}</span>
              <div className="ovstep__body">
                <h3 className="ovstep__title">{s.title}</h3>
                <p className="ovstep__detail">{s.detail}</p>
              </div>
              {s.to && <Link href={s.to.href} className={`btn btn--sm ${s.status === "current" ? "btn--primary" : "btn--tertiary"}`}>{s.to.label} <ArrowRight size={16} aria-hidden /></Link>}
            </li>
          ))}
        </ol>
      </section>

      <DecisionPanel id={id} />
    </div>
  );
}
