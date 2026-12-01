"use client";

import { Add, Close, Edit, Renew, TrashCan, Unlocked } from "@/components/icons";
import { useState } from "react";
import Modal from "@/components/Modal";
import { Checkbox, Empty, LoadError, Notice, PageHead, TableSkeleton, Tag, Restricted } from "@/components/ui";
import {
  api, MAX_GRANT_HOURS, ROLE_LABELS, type Invitation, type Limits, type Member, type MemberInput, type Project, type StaffRole, type SupportGrant,
} from "@/lib/api";
import { fmtDate, fmtDateTime, plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

const ROLES = Object.keys(ROLE_LABELS) as StaffRole[];
const ROLE_HELP: Record<StaffRole, string> = {
  county_admin: "Manages members. Does everything a reviewer does.",
  review_lead: "Does the whole review.",
  reviewer: "Does the whole review.",
  outside_reviewer: "Read only, on the applications and disciplines given below.",
};

/** What an outside reviewer was given, in words. */
function accessText(limits: Limits, projects: Project[] | undefined) {
  const names = (limits.applications ?? []).map((id) => projects?.find((p) => p.id === id)?.name ?? "an application");
  const shown = names.length > 2 ? `${names.slice(0, 2).join(", ")} and ${names.length - 2} more` : names.join(", ");
  return `${shown || "No applications"}${limits.disciplines?.length ? ` · ${limits.disciplines.join(", ")}` : ""}`;
}

type Dialog =
  | { kind: "invite" }
  | { kind: "edit"; member: Member }
  | { kind: "end"; member: Member }
  | { kind: "revoke"; invite: Invitation }
  | { kind: "grant" }
  | { kind: "revoke-grant"; grant: SupportGrant };

/** Invite someone, or change a member's role and limits (same fields; an existing member's email is fixed). */
function MemberForm({ member, projects, onClose, onDone }: {
  member?: Member; projects: Project[]; onClose: () => void; onDone: (message: string) => void;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<StaffRole>(member?.role ?? "reviewer");
  const [apps, setApps] = useState<Set<string>>(new Set(member?.limits.applications ?? []));
  const [disciplines, setDisciplines] = useState((member?.limits.disciplines ?? []).join(", "));
  const [ends, setEnds] = useState(member?.expires_at ? member.expires_at.slice(0, 10) : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const outside = role === "outside_reviewer";
  const today = new Date().toISOString().slice(0, 10);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const input: MemberInput = { role };
    if (outside) {
      input.limits = { applications: [...apps], disciplines: disciplines.split(",").map((d) => d.trim()).filter(Boolean) };
      input.expires_at = ends ? `${ends}T23:59:59Z` : null;
    }
    try {
      if (member) {
        await api.changeMember(member.id, input);
        onDone(`${member.name} is now ${ROLE_LABELS[role].toLowerCase()}.`);
      } else {
        await api.inviteMember(email, input);
        onDone(`Invitation sent to ${email.trim().toLowerCase()}. The link works for 7 days.`);
      }
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal title={member ? `Change ${member.name}` : "Invite a member"} onClose={onClose}
      footer={<>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="member-form" className="btn btn--primary" disabled={busy}>{member ? "Save" : "Send invitation"}</button>
      </>}>
      <form id="member-form" className="modal__form" onSubmit={submit}>
        {error && <Notice tone="red" title={error} />}
        {!member && (
          <label className="field">
            <span className="field__label">Email</span>
            <input className="input" type="email" required autoFocus autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span className="field__label">Role</span>
          <select className="select" value={role} onChange={(e) => setRole(e.target.value as StaffRole)}>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </select>
          <span className="helper">{ROLE_HELP[role]}</span>
        </label>
        {outside && (
          <>
            <fieldset className="field modal__apps">
              <legend className="field__label">Applications they may open</legend>
              {projects.length === 0 && <span className="helper">There are no applications yet.</span>}
              {projects.map((p) => (
                <Checkbox key={p.id} label={p.name} checked={apps.has(p.id)}
                  onChange={() => setApps((s) => { const next = new Set(s); if (next.has(p.id)) next.delete(p.id); else next.add(p.id); return next; })} />
              ))}
            </fieldset>
            <label className="field">
              <span className="field__label">Disciplines of findings they may see</span>
              <input className="input" required value={disciplines} placeholder="structural, geotechnical" onChange={(e) => setDisciplines(e.target.value)} />
              <span className="helper">Separate with commas. Use the discipline names shown on findings.</span>
            </label>
            <label className="field">
              <span className="field__label">Access ends on (optional)</span>
              <input className="input" type="date" min={today} value={ends} onChange={(e) => setEnds(e.target.value)} />
              <span className="helper">Access stops at the end of that day (UTC).</span>
            </label>
          </>
        )}
      </form>
    </Modal>
  );
}

/** Give platform staff read-only access for a while (C11). The reason is kept in the activity log. */
function GrantForm({ onClose, onDone }: { onClose: () => void; onDone: (message: string) => void }) {
  const [email, setEmail] = useState("");
  const [hours, setHours] = useState(4);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.createGrant({ grantee_email: email, hours, reason });
      onDone(`${email.trim().toLowerCase()} can read this county for ${plural(hours, "hour")}. Every request they make is logged.`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal title="Give support access" onClose={onClose}
      footer={<>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="grant-form" className="btn btn--primary" disabled={busy}>Give access</button>
      </>}>
      <form id="grant-form" className="modal__form" onSubmit={submit}>
        {error && <Notice tone="red" title={error} />}
        <label className="field">
          <span className="field__label">Platform staff email</span>
          <input className="input" type="email" required autoFocus autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          <span className="helper">They can read everything in this county, and change nothing. You can end it at any time.</span>
        </label>
        <label className="field">
          <span className="field__label">Hours</span>
          <input className="input" type="number" required min={1} max={MAX_GRANT_HOURS} value={hours} onChange={(e) => setHours(Number(e.target.value))} />
          <span className="helper">Between 1 and {MAX_GRANT_HOURS}. Access ends by itself.</span>
        </label>
        <label className="field">
          <span className="field__label">Why</span>
          <textarea className="textarea" required rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          <span className="helper">For example the support ticket. It is kept in the activity log.</span>
        </label>
      </form>
    </Modal>
  );
}

const GRANT_TONE = { active: "blue", expired: "gray", revoked: "red" } as const;
const GRANT_LABEL = { active: "Active", expired: "Ended", revoked: "Revoked" } as const;

function Confirm({ title, children, action, busy, error, onClose, onConfirm }: {
  title: string; children: React.ReactNode; action: string; busy: boolean; error: string; onClose: () => void; onConfirm: () => void;
}) {
  return (
    <Modal title={title} onClose={onClose}
      footer={<>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn--danger" disabled={busy} onClick={onConfirm}>{action}</button>
      </>}>
      {error && <Notice tone="red" title={error} />}
      <p>{children}</p>
    </Modal>
  );
}

export default function Members() {
  const access = useApi("access", api.access);
  const manage = !!access.data?.actions.includes("member.manage");
  const list = useApi(manage ? "members" : null, api.members);
  const projects = useApi(manage ? "projects" : null, api.projects);
  const grants = useApi(manage ? "members/grants" : null, api.supportGrants);
  const me = useApi("me", api.me);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const done = (message: string) => { setDialog(null); setNotice(message); setError(""); invalidate("members"); };   // also "members/grants"
  async function run(work: () => Promise<unknown>, message: string) {
    setBusy(true);
    setError("");
    try { await work(); done(message); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  async function resend(invite: Invitation) {
    setNotice("");
    try { await api.resendInvite(invite.id); done(`A new link was sent to ${invite.email}. The old one stopped working.`); } catch (e) { setNotice(""); setError((e as Error).message); }
  }

  if (access.data && !manage) return <Restricted title="Members" who="Only county admins manage members." county={access.data.county.name} />;
  const members = list.data?.members ?? [];
  const invites = list.data?.invitations ?? [];

  return (
    <div className="page dashpage">
      <PageHead title="Members"
        sub={access.data ? `People who can sign in to ${access.data.county.name}, and invitations waiting to be accepted.` : undefined}
        actions={manage ? <button className="btn btn--primary" onClick={() => { setNotice(""); setDialog({ kind: "invite" }); }}>Invite a member <Add size={16} aria-hidden /></button> : undefined} />

      {notice && <Notice tone="green" title={notice} />}
      {error && !dialog && <Notice tone="red" title={error} />}
      {access.error && !access.data && <LoadError what="your access" message={access.error} onRetry={access.reload} />}
      {list.error && !list.data && <LoadError what="members" message={list.error} onRetry={list.reload} />}
      {(access.loading || list.loading) && !list.data && <TableSkeleton rows={4} cols={5} />}

      {list.data && (
        <>
          <section className="section" style={{ marginTop: 0 }}>
            <div className="section__head"><h2 className="section__title">Members</h2><span className="section__aside count-line">{plural(members.length, "member")}</span></div>
            <div className="tablewrap" tabIndex={0} role="region" aria-label="Member list">
              <table className="dt dt--stack">
                <thead><tr><th>Person</th><th>Role</th><th>Access</th><th className="shrink">Joined</th><th className="shrink"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {members.map((m, i) => (
                    <tr key={m.id} style={{ "--i": i } as React.CSSProperties}>
                      <td>{m.name}{me.data?.id === m.user_id && <> <Tag>You</Tag></>}<div className="helper">{m.email}</div></td>
                      <td><Tag tone={m.role === "county_admin" ? "blue" : "gray"}>{ROLE_LABELS[m.role]}</Tag></td>
                      <td data-label="Access">
                        {m.role === "outside_reviewer" ? (
                          <>
                            {accessText(m.limits, projects.data)}
                            {m.expires_at && <div className="helper">{m.expired ? <Tag tone="red">Expired {fmtDate(m.expires_at)}</Tag> : `Until ${fmtDate(m.expires_at)}`}</div>}
                          </>
                        ) : <span className="muted">Everything in the county</span>}
                      </td>
                      <td className="shrink" data-label="Joined">{fmtDate(m.created_at)}</td>
                      <td className="shrink">
                        <button className="btn btn--ghost btn--sm" onClick={() => { setError(""); setDialog({ kind: "edit", member: m }); }}>Change <Edit size={16} aria-hidden /></button>
                        <button className="btn btn--ghost btn--sm" onClick={() => { setError(""); setDialog({ kind: "end", member: m }); }}>End access <TrashCan size={16} aria-hidden /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="section">
            <div className="section__head"><h2 className="section__title">Invitations</h2><span className="section__aside count-line">{plural(invites.length, "invitation")}</span></div>
            {invites.length === 0 ? (
              <Empty title="No invitations waiting">Invite a colleague or an outside firm. They get an email with a link that works for 7 days.</Empty>
            ) : (
              <div className="tablewrap" tabIndex={0} role="region" aria-label="Invitation list">
                <table className="dt dt--stack">
                  <thead><tr><th>Email</th><th>Role</th><th>Status</th><th className="shrink">Sent</th><th className="shrink"><span className="sr-only">Actions</span></th></tr></thead>
                  <tbody>
                    {invites.map((v, i) => (
                      <tr key={v.id} style={{ "--i": i } as React.CSSProperties}>
                        <td>{v.email}{v.invited_by && <div className="helper">Invited by {v.invited_by}</div>}</td>
                        <td>
                          <Tag>{ROLE_LABELS[v.role]}</Tag>
                          {v.role === "outside_reviewer" && <div className="helper">{accessText(v.limits, projects.data)}</div>}
                        </td>
                        <td>{v.expired ? <Tag tone="red">Expired</Tag> : <Tag tone="blue">Pending until {fmtDate(v.valid_until)}</Tag>}</td>
                        <td className="shrink">{fmtDate(v.created_at)}</td>
                        <td className="shrink">
                          <button className="btn btn--ghost btn--sm" onClick={() => resend(v)}>Resend <Renew size={16} aria-hidden /></button>
                          <button className="btn btn--ghost btn--sm" onClick={() => { setError(""); setDialog({ kind: "revoke", invite: v }); }}>Revoke <Close size={16} aria-hidden /></button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="section">
            <div className="section__head"><h2 className="section__title">Support access</h2><span className="section__aside count-line">{plural(grants.data?.filter((g) => g.status === "active").length ?? 0, "active grant")}</span></div>
            <p className="helper" style={{ marginBottom: 16 }}>
              Our platform staff cannot open your applications. If you want help with one, give them read-only access for a few hours. They cannot
              change anything, every request they make is written to the activity log, and you can end it at any time.
            </p>
            <div className="tools">
              <button className="btn btn--tertiary" onClick={() => { setNotice(""); setDialog({ kind: "grant" }); }}>Give support access <Unlocked size={16} aria-hidden /></button>
            </div>
            {grants.data && grants.data.length === 0 && <Empty title="No support access given">Nobody from the platform team can open this county.</Empty>}
            {grants.data && grants.data.length > 0 && (
              <div className="tablewrap" tabIndex={0} role="region" aria-label="Support grants">
                <table className="dt dt--stack">
                  <thead><tr><th>Person</th><th>Why</th><th>Window</th><th>Status</th><th className="num">Requests</th><th className="shrink"><span className="sr-only">Actions</span></th></tr></thead>
                  <tbody>
                    {grants.data.map((g, i) => (
                      <tr key={g.id} style={{ "--i": i } as React.CSSProperties}>
                        <td>{g.grantee_name}<div className="helper">{g.grantee_email}</div></td>
                        <td>{g.reason}{g.granted_by && <div className="helper">Given by {g.granted_by}</div>}</td>
                        <td>{fmtDateTime(g.starts_at)} to {fmtDateTime(g.ends_at)}</td>
                        <td><Tag tone={GRANT_TONE[g.status]}>{GRANT_LABEL[g.status]}</Tag></td>
                        <td className="num">{g.uses.toLocaleString()}{g.last_used_at && <div className="helper">last {fmtDateTime(g.last_used_at)}</div>}</td>
                        <td className="shrink">
                          {g.status === "active" && <button className="btn btn--ghost btn--sm" onClick={() => { setError(""); setDialog({ kind: "revoke-grant", grant: g }); }}>End now <Close size={16} aria-hidden /></button>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {dialog?.kind === "grant" && <GrantForm onClose={() => setDialog(null)} onDone={done} />}
      {dialog?.kind === "revoke-grant" && (
        <Confirm title="End support access" action="End access" busy={busy} error={error} onClose={() => setDialog(null)}
          onConfirm={() => run(() => api.revokeGrant(dialog.grant.id), `Support access for ${dialog.grant.grantee_name} ended.`)}>
          {dialog.grant.grantee_name} can no longer open this county from their next request.
        </Confirm>
      )}
      {dialog?.kind === "invite" && <MemberForm projects={projects.data ?? []} onClose={() => setDialog(null)} onDone={done} />}
      {dialog?.kind === "edit" && <MemberForm member={dialog.member} projects={projects.data ?? []} onClose={() => setDialog(null)} onDone={done} />}
      {dialog?.kind === "end" && (
        <Confirm title="End access" action="End access" busy={busy} error={error} onClose={() => setDialog(null)}
          onConfirm={() => run(() => api.endMember(dialog.member.id), `${dialog.member.name} no longer has access.`)}>
          {dialog.member.name} loses access to this county at once. Their account stays and their past work stays in the activity log.
        </Confirm>
      )}
      {dialog?.kind === "revoke" && (
        <Confirm title="Revoke invitation" action="Revoke" busy={busy} error={error} onClose={() => setDialog(null)}
          onConfirm={() => run(() => api.revokeInvite(dialog.invite.id), `The invitation for ${dialog.invite.email} was revoked.`)}>
          The link in the email to {dialog.invite.email} stops working.
        </Confirm>
      )}
    </div>
  );
}
