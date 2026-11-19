"use client";

import { useEffect, useState } from "react";
import { Checkbox, Empty, LoadError, Notice, PageHead, TableSkeleton, Tag } from "@/components/ui";
import { api, type QueueRow } from "@/lib/api";
import { plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

const ROLE: Record<string, string> = { county_admin: "County admin", review_lead: "Review lead", reviewer: "Reviewer" };

/** Who is in each discipline queue (T5.3, F4): a queue with nobody in it is open to all staff; with people in it, only they can take its work. */
export default function QueuesPage() {
  const queues = useApi("queues", api.queues);
  const staff = useApi("queue-staff", api.queueStaff);
  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="Queues" docTitle="Queues"
        sub="Review work waits in queues, one for each discipline a workflow names. Put the staff who do that work in the queue; a review lead can then assign tasks to them. A queue with nobody in it is open to all staff." />
      {queues.error && !queues.data && <LoadError what="the queues" message={queues.error} onRetry={queues.reload} />}
      {(!queues.data || !staff.data) && !queues.error && <TableSkeleton rows={3} cols={2} />}
      {queues.data && staff.data && queues.data.length === 0 && <Empty title="No queues yet">Queues appear when a workflow has a step for a person.</Empty>}
      {queues.data && staff.data && queues.data.map((q) => <Queue key={q.queue} row={q} staff={staff.data!} />)}
    </div>
  );
}

function Queue({ row, staff }: { row: QueueRow; staff: { user_id: string; name: string; email: string; role: string }[] }) {
  const [chosen, setChosen] = useState<Set<string>>(new Set(row.members.map((m) => m.user_id)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { setChosen(new Set(row.members.map((m) => m.user_id))); }, [row]);
  const same = chosen.size === row.members.length && row.members.every((m) => chosen.has(m.user_id));

  async function save() {
    setBusy(true); setError(""); setSaved(false);
    try { await api.setQueueMembers(row.queue, [...chosen]); invalidate("queues"); setSaved(true); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return (
    <section className="section" aria-labelledby={`q-${row.queue}`}>
      <div className="section__head">
        <h2 id={`q-${row.queue}`} className="section__title">{row.queue.replace(/_/g, " ")}</h2>
        <span className="section__aside">
          {row.open ? <Tag>Open to all staff</Tag> : <Tag tone="blue">{plural(row.members.length, "member")}</Tag>} · {plural(row.open_tasks, "task")} waiting
        </span>
      </div>
      <ul className="applist">
        {staff.map((s) => (
          <li key={s.user_id} className="applist__item">
            <div className="applist__text"><span className="applist__name">{s.name}</span><span className="applist__meta">{ROLE[s.role] ?? s.role} · {s.email}</span></div>
            <Checkbox label={`${s.name} is in the ${row.queue} queue`} hideLabel checked={chosen.has(s.user_id)}
              onChange={() => setChosen((c) => { const n = new Set(c); if (n.has(s.user_id)) n.delete(s.user_id); else n.add(s.user_id); return n; })} />
          </li>
        ))}
      </ul>
      {error && <Notice tone="red" title="The queue was not saved">{error}</Notice>}
      <div className="form-actions" style={{ marginTop: 16 }}>
        <button className="btn btn--primary" disabled={busy || same} onClick={save}>{busy ? "Saving…" : "Save members"}</button>
        {saved && same && <span className="helper" role="status">Saved.</span>}
      </div>
    </section>
  );
}
