"use client";

import { Play } from "@carbon/icons-react";
import { useState } from "react";
import { StepKey, api } from "@/lib/api";
import { STEP_LABEL, useProjectData } from "@/lib/data";
import { Empty, Notice, TableSkeleton } from "./ui";

/** Shown instead of a list when the step that produces it has not run (or is running / failed). */
export function StepGate({ step, title, children }: { step: StepKey; title: string; children?: React.ReactNode }) {
  const { id, steps, project, refresh } = useProjectData();
  const [error, setError] = useState("");
  const state = steps.find((s) => s.key === step);
  const can = project.data?.intake.can_extract;

  if (state?.status === "running" || state?.status === "queued") {
    return <div><p className="muted" style={{ marginBottom: 16 }}>{STEP_LABEL[step]} is {state.status === "running" ? "running" : "queued"}. The list fills in when it finishes.</p><TableSkeleton rows={6} /></div>;
  }
  return (
    <>
      {state?.status === "failed" && <Notice tone="red" title={`${STEP_LABEL[step]} failed`}>{state.error || "The worker reported an error."}</Notice>}
      {error && <Notice tone="red" title="Could not start the step">{error}</Notice>}
      <Empty title={title}
        action={<button className="btn btn--primary" disabled={!can}
          onClick={() => api.extract(id, [step]).then(refresh).catch((e) => setError(e.message))}>
          Run {STEP_LABEL[step].toLowerCase()} <Play size={16} aria-hidden />
        </button>}>
        {children}{!can && " Intake has blocking items; fix them on the Overview first."}
      </Empty>
    </>
  );
}
