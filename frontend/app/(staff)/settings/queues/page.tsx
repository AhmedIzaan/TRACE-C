"use client";

import { useState } from "react";
import { Checkbox, Empty, LoadError, Notice, PageHead, Restricted, TableSkeleton } from "@/components/ui";
import { api, type QueueRow } from "@/lib/api";
import { plural, queueName } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

const ROLE: Record<string, string> = { county_admin: "County admin", review_lead: "Review lead", reviewer: "Reviewer" };

/** Who is in each discipline queue (T5.3, F4), as one table: people down the side, queues across. A queue with nobody in it is open to all
 *  staff; with people in it, only they can take its work. Changes are saved together. */
export default function QueuesPage() {
  const access = useApi("access", api.access);
  const may = !!access.data?.actions.includes("queue.manage");
  const queues = useApi(may ? "queues" : null, api.queues);
  const staff = useApi(may ? "queue-staff" : null, api.queueStaff);
  // Only the queues someone has changed here; the rest follow the server.
  const [edits, setEdits] = useState<Record<string, string[]>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  if (access.data && !may) return <Restricted title="Queues" who="Only county admins and review leads manage queues." county={access.data.county.name} />;

  const rows = queues.data ?? [];
  const inQueue = (q: QueueRow) => edits[q.queue] ?? q.members.map((m) => m.user_id);
  const changed = rows.filter((q) => {
    const now = inQueue(q);
    return now.length !== q.members.length || q.members.some((m) => !now.includes(m.user_id));
  });
  const toggle = (q: QueueRow, user: string) => {
    setSaved(false);
    setEdits((e) => { const now = e[q.queue] ?? q.members.map((m) => m.user_id); return { ...e, [q.queue]: now.includes(user) ? now.filter((u) => u !== user) : [...now, user] }; });
  };
  const who = (q: QueueRow) => (inQueue(q).length === 0 ? "Open to all staff" : plural(inQueue(q).length, "person", "people"));

  async function save() {
    setBusy(true); setError(""); setSaved(false);
    for (const q of changed) {
      try {
        await api.setQueueMembers(q.queue, inQueue(q));
      } catch (e) {
        setError(`${queueName(q.queue)}: ${(e as Error).message}`);
        invalidate("queues"); setBusy(false);
        return;
      }
    }
    invalidate("queues"); setEdits({}); setSaved(true); setBusy(false);
  }

  const loading = !error && !queues.error && !staff.error && (!queues.data || !staff.data);
  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="Queues"
        sub="Review work waits in a queue for each discipline. Tick who does that work: only they can take its tasks. A queue with nobody ticked is open to all staff." />
      {queues.error && !queues.data && <LoadError what="the queues" message={queues.error} onRetry={queues.reload} />}
      {staff.error && !staff.data && <LoadError what="the staff list" message={staff.error} onRetry={staff.reload} />}
      {loading && <TableSkeleton rows={4} cols={4} />}
      {queues.data && staff.data && rows.length === 0 && <Empty title="No queues yet">Queues appear when a workflow has a step for a person.</Empty>}
      {staff.data && rows.length > 0 && (
        <>
          <ul className="queuesum">
            {rows.map((q) => (
              <li key={q.queue}>
                <span className="queuesum__name">{queueName(q.queue)}</span>
                <span>{who(q)}</span>
                <span className="queuesum__tasks">{plural(q.open_tasks, "task")} waiting</span>
              </li>
            ))}
          </ul>
          <div className="matrixwrap" tabIndex={0} role="region" aria-label="Who is in each queue">
            <table className="matrix">
              <thead>
                <tr><th scope="col">Staff member</th>{rows.map((q) => <th key={q.queue} scope="col" className="matrix__col">{queueName(q.queue)}</th>)}</tr>
              </thead>
              <tbody>
                {staff.data.map((s) => (
                  <tr key={s.user_id}>
                    <th scope="row"><span className="matrix__name">{s.name}</span><span className="matrix__meta">{ROLE[s.role] ?? s.role} · {s.email}</span></th>
                    {rows.map((q) => (
                      <td key={q.queue} data-queue={queueName(q.queue)}>
                        <Checkbox label={`${s.name} is in the ${queueName(q.queue)} queue`} hideLabel checked={inQueue(q).includes(s.user_id)} onChange={() => toggle(q, s.user_id)} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {error && <Notice tone="red" title="Not everything was saved">{error}</Notice>}
          <div className="form-actions savebar">
            <button className="btn btn--primary" disabled={busy || changed.length === 0} onClick={save}>{busy ? "Saving…" : "Save changes"}</button>
            <button className="btn btn--ghost" disabled={busy || changed.length === 0} onClick={() => { setEdits({}); setError(""); }}>Discard</button>
            <span className="helper" role="status">{changed.length > 0 ? `Not saved yet: ${changed.map((q) => queueName(q.queue)).join(", ")}` : saved ? "Saved." : ""}</span>
          </div>
        </>
      )}
    </div>
  );
}
