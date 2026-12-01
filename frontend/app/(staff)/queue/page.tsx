"use client";

import { ArrowRight, ErrorFilled, Flag, FlagFilled } from "@/components/icons";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Checkbox, Empty, LoadError, Notice, PageHead, Segmented, TableSkeleton, Tag } from "@/components/ui";
import { api, type TaskRow } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { fmtDate, plural, queueName } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useApi } from "@/lib/useApi";

type View = "mine" | "unassigned" | "all";

/** The staff queue, "my work" (T5.5, J4, I12, I14): the tasks waiting for people, by who has them, queue and due date; expedited applications and
 *  overdue tasks first. The main signal for a reviewer: it refreshes by itself. */
export default function QueuePage() {
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const lead = !!access.data?.actions.includes("task.assign");
  const tasks = useApi("tasks", api.tasks);
  const [view, setView] = useState<View>("mine");
  const [queue, setQueue] = useState("all");
  const [late, setLate] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const { reload } = tasks;
  useEffect(() => { const t = setInterval(() => { reload(); }, 20000); return () => clearInterval(t); }, [reload]);

  const all = tasks.data ?? [];
  const queues = [...new Set(all.map((t) => t.queue).filter(Boolean) as string[])].sort();
  const counts = { mine: all.filter((t) => t.mine).length, unassigned: all.filter((t) => !t.assignee).length, all: all.length };
  const shown = useMemo(() => all.filter((t) =>
    (view === "all" || (view === "mine" ? t.mine : !t.assignee)) && (queue === "all" || t.queue === queue) && (!late || t.overdue)), [all, view, queue, late]);

  async function act(key: string, fn: () => Promise<unknown>) {
    setBusy(key); setError("");
    try { await fn(); await reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  }

  return (
    <div className="page dashpage">
      <PageHead title="My work" docTitle="My work" sub="Review tasks waiting for a person. Expedited applications and overdue tasks come first." />
      {tasks.error && !tasks.data && <LoadError what="your work" message={tasks.error} onRetry={tasks.reload} />}
      {tasks.loading && !tasks.data && <TableSkeleton rows={5} cols={5} />}
      {error && <Notice tone="red" title="That did not go through">{error}</Notice>}
      {tasks.data && (
        <>
          <div className="tools">
            <Segmented label="Show" value={view} onChange={setView} options={[
              { value: "mine", label: "Mine", count: counts.mine }, { value: "unassigned", label: "Unassigned", count: counts.unassigned }, { value: "all", label: "All", count: counts.all }]} />
            <select className="select" style={{ width: 200 }} aria-label="Queue" value={queue} onChange={(e) => setQueue(e.target.value)}>
              <option value="all">All queues</option>
              {queues.map((q) => <option key={q} value={q}>{q.replace(/_/g, " ")}</option>)}
            </select>
            <Checkbox label="Overdue only" checked={late} onChange={() => setLate(!late)} />
            <span className="count-line" aria-live="polite">{plural(shown.length, "task")}</span>
          </div>
          {shown.length === 0 ? (
            <Empty scene={view === "mine" ? "done" : "sheets"} title={view === "mine" ? "Nothing is yours right now" : "Nothing to show"}>
              {view === "mine" && counts.unassigned > 0 ? `${plural(counts.unassigned, "task")} waiting in your queues. Switch to Unassigned to take one.` : "Tasks appear here when a review reaches a person's step."}
            </Empty>
          ) : (
            <div className="tablewrap" onKeyDown={rowKeys}>
              <table className="dt dt--stack">
                <thead><tr><th>Application</th><th>Task</th><th className="shrink">Due</th><th>With</th><th className="shrink"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {shown.map((t, i) => <Row key={t.id} t={t} i={i} lead={lead} busy={busy} act={act} />)}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Row({ t, i, lead, busy, act }: { t: TaskRow; i: number; lead: boolean; busy: string; act: (key: string, fn: () => Promise<unknown>) => void }) {
  const rush = t.project.priority === "expedited";
  return (
    <tr data-row tabIndex={0} style={{ "--i": i } as React.CSSProperties}>
      <td>
        <Link href={`/projects/${t.project.id}`}>{t.project.name}</Link>
        {rush && <> <Tag tone="red" icon={FlagFilled}>Expedited</Tag></>}
        <div className="helper">{t.project.record_number && <span className="mono">{t.project.record_number}</span>}{t.project.address ? ` · ${t.project.address}` : ""}</div>
      </td>
      <td>{t.title}{t.queue && <div className="helper">{queueName(t.queue)} queue</div>}</td>
      <td className="shrink" data-label="Due">
        {t.due_on ? fmtDate(t.due_on) : <span className="muted">–</span>}
        {t.overdue && <div><Tag tone="red" icon={ErrorFilled}>Overdue</Tag></div>}
      </td>
      <td data-label="With">{t.assignee ? (t.mine ? "You" : t.assignee.name ?? "Someone") : <span className="muted">Nobody yet</span>}</td>
      <td className="shrink">
        <div className="rowflags" style={{ justifyContent: "flex-end", flexWrap: "nowrap", whiteSpace: "nowrap" }}>
          {!t.assignee && t.can_claim && <button className="btn btn--primary btn--sm" disabled={!!busy} onClick={() => act(t.id, () => api.claimTask(t.id))}>Take it</button>}
          {t.mine && <button className="btn btn--ghost btn--sm" disabled={!!busy} onClick={() => act(t.id, () => api.releaseTask(t.id))}>Put back</button>}
          {lead && (
            <button className="btn btn--ghost btn--sm" disabled={!!busy} aria-label={rush ? "Remove the expedited flag" : "Flag as expedited"} title={rush ? "Remove the expedited flag" : "Flag as expedited"}
              onClick={() => act(t.id, () => api.setPriority(t.project.id, rush ? "normal" : "expedited"))}>
              {rush ? <FlagFilled size={16} aria-hidden /> : <Flag size={16} aria-hidden />}
            </button>
          )}
          <Link href={`/projects/${t.project.id}`} className="btn btn--tertiary btn--sm">Open <ArrowRight size={16} aria-hidden /></Link>
        </div>
      </td>
    </tr>
  );
}
