"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { fmtDate, queueName } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";
import { Tag } from "./ui";

/** The reviewer's task on this application (T6.1): what they were asked to do here, when it is due, and the buttons to take it, put it back or mark it done. Shown at the top of the workspace. */
export default function TaskBar({ projectId }: { projectId: string }) {
  const tasks = useApi("tasks", api.tasks);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const mine = (tasks.data ?? []).filter((t) => t.project.id === projectId);
  if (mine.length === 0) return null;

  async function act(fn: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await fn(); invalidate("tasks"); invalidate(`p:${projectId}:`); await tasks.reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="taskbar" role="region" aria-label="Your task on this application">
      {mine.map((t) => (
        <div key={t.id} className="taskbar__item">
          <span className="taskbar__title">{t.title}</span>
          <span className="helper">{t.queue ? `${queueName(t.queue)} queue` : ""}{t.due_on ? ` · due ${fmtDate(t.due_on)}` : ""}{t.assignee && !t.mine ? ` · with ${t.assignee.name ?? "someone"}` : ""}</span>
          {t.overdue && <Tag tone="red">Overdue</Tag>}
          <span className="taskbar__spacer" />
          {!t.assignee && t.can_claim && <button className="btn btn--tertiary btn--sm" disabled={busy} onClick={() => act(() => api.claimTask(t.id))}>Take it</button>}
          {t.mine && <button className="btn btn--ghost btn--sm" disabled={busy} onClick={() => act(() => api.releaseTask(t.id))}>Put back</button>}
          {(t.mine || (!t.assignee && t.can_claim)) && <button className="btn btn--tertiary btn--sm" disabled={busy} onClick={() => act(() => api.completeStep(projectId, t.id))}>Mark my review done</button>}
        </div>
      ))}
      {error && <span className="helper wf__error" role="alert">{error}</span>}
    </div>
  );
}
