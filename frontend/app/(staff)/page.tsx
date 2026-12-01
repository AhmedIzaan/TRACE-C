"use client";

import { Add, ArrowRight } from "@/components/icons";
import Link from "next/link";
import { Panel, Stats } from "@/components/Dash";
import FirstRun from "@/components/FirstRun";
import { LoadError, Notice, PageHead, Skeleton, Tag } from "@/components/ui";
import { api, STAFF_STATE, type ApplicationState, type Project, type TaskRow } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { fmtDate, plural, queueName } from "@/lib/format";
import { staffGroup, stateTone } from "@/lib/projects";
import { useApi } from "@/lib/useApi";

/** The staff dashboard: what is waiting, this person's tasks, the applications the county has to act on (oldest first), where the open ones
 *  stand, and, for those who may read them, the review times. */
export default function Dashboard() {
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const may = (action: string) => !!access.data?.actions.includes(action);
  const projects = useApi("projects", api.projects);
  const tasks = useApi(may("task.read") ? "tasks" : null, api.tasks);
  const closedToRoot = active?.role === "platform" && !!projects.error && !projects.data;     // no support grant here: the API answers 404 (T1.4)

  const all = projects.data ?? [];
  const count = (g: ReturnType<typeof staffGroup>) => (projects.data ? all.filter((p) => staffGroup(p.state) === g).length : undefined);
  const mine = (tasks.data ?? []).filter((t) => t.mine);
  const open = (tasks.data ?? []).filter((t) => !t.assignee && t.can_claim);
  const overdue = mine.filter((t) => t.overdue).length;
  const county = all.filter((p) => staffGroup(p.state) === "intake" || staffGroup(p.state) === "progress")
    .sort((a, b) => (a.priority === b.priority ? a.created_at.localeCompare(b.created_at) : a.priority === "expedited" ? -1 : 1));

  return (
    <div className="page dashpage">
      <PageHead title="Dashboard"
        sub={projects.data ? (county.length ? `${plural(county.length, "application")} waiting on the county.` : "Nothing is waiting on the county.") : undefined}
        actions={closedToRoot || !may("project.create") ? undefined : <Link href="/projects/new" className="btn btn--primary">New application <Add size={16} aria-hidden /></Link>} />

      {closedToRoot && (
        <Notice tone="blue" title={`You can set up ${active?.name}, not open its applications.`}
          action={<Link href="/settings/permit-types" className="btn btn--tertiary btn--sm">Permit types <ArrowRight size={16} aria-hidden /></Link>}>
          Platform staff configure a county at any time (Permit types, County). Its applications open only while a county admin has given you a support grant (Members, Support access).
        </Notice>
      )}
      {projects.error && !projects.data && !closedToRoot && <LoadError what="applications" message={projects.error} onRetry={projects.reload} />}
      {!closedToRoot && projects.data && <FirstRun hasProjects={projects.data.length > 0} />}

      {!closedToRoot && (
        <div className="dash__stack">
          <Stats label="What is waiting" items={[
            { id: "intake", label: "At intake", value: count("intake"), href: "/projects?tab=intake" },
            { id: "progress", label: "In progress", value: count("progress"), href: "/projects?tab=progress" },
            { id: "waiting", label: "Waiting on applicant", value: count("waiting"), href: "/projects?tab=waiting" },
            ...(may("task.read") ? [{ id: "tasks", label: "My tasks", value: tasks.data ? mine.length : undefined, href: "/queue", strong: true, note: overdue ? <Tag tone="red">{overdue} overdue</Tag> : undefined }] : []),
          ]} />
          <div className="dgrid">
            <div className="dgrid__main">
              {may("task.read") && <Tasks mine={mine} open={open} loading={!tasks.data && !tasks.error} error={tasks.error && !tasks.data ? tasks.error : ""} retry={tasks.reload} />}
              <Waiting rows={county} loading={!projects.data && !projects.error} />
            </div>
            <div className="dgrid__side">
              {projects.data && <ByState rows={all} />}
              {may("report.read") && <Times />}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const More = ({ href, children }: { href: string; children: string }) => <Link href={href} className="textlink">{children} <ArrowRight size={16} aria-hidden /></Link>;

/** This person's tasks; when they have none, the ones they could take. */
function Tasks({ mine, open, loading, error, retry }: { mine: TaskRow[]; open: TaskRow[]; loading: boolean; error: string; retry: () => void }) {
  const rows = (mine.length ? mine : open).slice(0, 5);
  const title = !mine.length && open.length ? "Tasks you can take" : "My tasks";
  return (
    <Panel title={title} flush={rows.length > 0} action={<More href="/queue">All tasks</More>}>
      {loading ? <Skeleton h={120} /> : error ? <LoadError what="your tasks" message={error} onRetry={retry} />
        : !rows.length ? <p className="helper">Nothing is yours right now, and nothing is waiting in your queues.</p>
        : (
          <table className="apptable" aria-label={title}>
            <thead><tr><th scope="col">Application</th><th scope="col">Task</th><th scope="col" className="apptable__when">Due</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id}>
                  <th scope="row"><Link href={`/projects/${t.project.id}`} className="apptable__name">{t.project.name}</Link><span className="apptable__meta">{[t.project.record_number, t.project.address].filter(Boolean).join(" · ")}</span></th>
                  <td>{t.title}<span className="apptable__meta">{t.queue ? `${queueName(t.queue)} queue` : ""}</span></td>
                  <td className="apptable__when">{t.overdue ? <Tag tone="red">Overdue</Tag> : t.due_on ? fmtDate(t.due_on) : "–"}</td>
                  <td className="apptable__act"><Link href={`/projects/${t.project.id}`} className="btn btn--tertiary btn--sm" aria-label={`Open ${t.project.name}`}>Open <ArrowRight size={16} aria-hidden /></Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
    </Panel>
  );
}

function Waiting({ rows, loading }: { rows: Project[]; loading: boolean }) {
  return (
    <Panel title="Waiting on the county, oldest first" flush={rows.length > 0} action={<More href="/projects">All applications</More>}>
      {loading ? <Skeleton h={160} /> : !rows.length ? <p className="helper">Nothing is waiting on the county.</p> : (
        <table className="apptable" aria-label="Applications waiting on the county">
          <thead><tr><th scope="col">Application</th><th scope="col">Status</th><th scope="col" className="apptable__when">Opened</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
          <tbody>
            {rows.slice(0, 6).map((p) => (
              <tr key={p.id}>
                <th scope="row"><Link href={`/projects/${p.id}`} className="apptable__name">{p.name}</Link><span className="apptable__meta">{[p.record_number, p.address || p.jurisdiction].filter(Boolean).join(" · ")}</span></th>
                <td>{p.state && <Tag tone={stateTone(p.state)}>{STAFF_STATE[p.state]}</Tag>}{p.priority === "expedited" && <> <Tag tone="red">Expedited</Tag></>}{p.processing_failed && <> <Tag tone="red">Processing failed</Tag></>}</td>
                <td className="apptable__when">{fmtDate(p.created_at)}</td>
                <td className="apptable__act"><Link href={`/projects/${p.id}`} className="btn btn--tertiary btn--sm" aria-label={`Open ${p.name}`}>Open <ArrowRight size={16} aria-hidden /></Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

/** The open applications by state, as bars of one scale. */
function ByState({ rows }: { rows: Project[] }) {
  const open = rows.filter((p) => p.state && staffGroup(p.state) !== "closed");
  const counts = open.reduce((m, p) => m.set(p.state!, (m.get(p.state!) ?? 0) + 1), new Map<ApplicationState, number>());
  const most = Math.max(1, ...counts.values());
  return (
    <Panel title="Open applications">
      {!open.length ? <p className="helper">None open.</p> : (
        <ul className="bars">
          {[...counts.entries()].sort((a, b) => b[1] - a[1]).map(([s, n]) => (
            <li key={s} style={{ "--share": n / most } as React.CSSProperties}><span className="bars__name">{STAFF_STATE[s]}</span><span className="bars__n">{n}</span><i aria-hidden /></li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Times() {
  const data = useApi("reports:90", () => api.reportsSummary(90));
  const d = data.data;
  const days = (v: number | null | undefined) => (v === null || v === undefined ? "–" : `${v} days`);
  return (
    <Panel title="Last 90 days" action={<More href="/reports">Reports</More>}>
      {data.error && !d ? <LoadError what="the reports" message={data.error} onRetry={data.reload} /> : !d ? <Skeleton h={100} /> : (
        <dl className="facts">
          <div><dt>Rounds sent</dt><dd>{d.rounds.released}</dd></div>
          <div><dt>Average days per round</dt><dd>{days(d.rounds.average_days)}</dd></div>
          <div><dt>Average days to the intake decision</dt><dd>{days(d.rounds.submission_to_intake_decision_days.average)}</dd></div>
          <div><dt>Approved</dt><dd>{d.rounds_per_application.approved}</dd></div>
        </dl>
      )}
    </Panel>
  );
}
