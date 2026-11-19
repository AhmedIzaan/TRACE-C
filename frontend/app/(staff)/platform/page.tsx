"use client";

import { Add, UserFollow } from "@carbon/icons-react";
import Link from "next/link";
import { useState } from "react";
import Modal from "@/components/Modal";
import { LoadError, Notice, PageHead, TableSkeleton, Tag } from "@/components/ui";
import { api, type CountyUsage } from "@/lib/api";
import { fmtDate, fmtDateTime, plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

type Dialog = { kind: "county" } | { kind: "admin"; county: CountyUsage };

/** Short name rule of the API: 2-60 lower-case letters, digits and dashes. */
const slugOf = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);

function CountyForm({ onClose, onDone }: { onClose: () => void; onDone: (message: string) => void }) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [edited, setEdited] = useState(false);
  const [state, setState] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.createCounty(slug, name, state);
      onDone(`${name.trim()} was created. Invite its first admin next.`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal title="New county" onClose={onClose}
      footer={<>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="county-form" className="btn btn--primary" disabled={busy}>Create county</button>
      </>}>
      <form id="county-form" className="modal__form" onSubmit={submit}>
        {error && <Notice tone="red" title={error} />}
        <label className="field">
          <span className="field__label">Name</span>
          <input className="input" required autoFocus value={name} onChange={(e) => { setName(e.target.value); if (!edited) setSlug(slugOf(e.target.value)); }} />
        </label>
        <label className="field">
          <span className="field__label">Short name</span>
          <input className="input" required pattern="[a-z0-9][a-z0-9\-]{0,58}[a-z0-9]" value={slug} onChange={(e) => { setSlug(e.target.value); setEdited(true); }} />
          <span className="helper">Lower-case letters, digits and dashes. It goes in the county&apos;s address and cannot be changed.</span>
        </label>
        <label className="field">
          <span className="field__label">State (optional)</span>
          <input className="input" maxLength={2} placeholder="TX" value={state} onChange={(e) => setState(e.target.value.toUpperCase())} />
        </label>
      </form>
    </Modal>
  );
}

function AdminForm({ county, onClose, onDone }: { county: CountyUsage; onClose: () => void; onDone: (message: string) => void }) {
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.inviteFirstAdmin(county.id, email);
      onDone(`Invitation sent to ${email.trim().toLowerCase()}. The link works for 7 days.`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal title={`First admin of ${county.name}`} onClose={onClose}
      footer={<>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="admin-form" className="btn btn--primary" disabled={busy}>Send invitation</button>
      </>}>
      <form id="admin-form" className="modal__form" onSubmit={submit}>
        {error && <Notice tone="red" title={error} />}
        <label className="field">
          <span className="field__label">Email</span>
          <input className="input" type="email" required autoFocus autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          <span className="helper">They become the county&apos;s admin and invite everyone else. You can invite more admins later, at any time.</span>
        </label>
      </form>
    </Modal>
  );
}

/** The platform root's page: every county with its usage (counts only), new counties, first admins. County data stays closed
 * unless the county admin gives a support grant (Members, Support access). */
export default function Platform() {
  const me = useApi("me", api.me);
  const root = !!me.data?.is_platform_root;
  const list = useApi(root ? "platform" : null, api.platformCounties);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [notice, setNotice] = useState("");
  const done = (message: string) => { setDialog(null); setNotice(message); invalidate("platform"); };

  if (me.data && !root) {
    return (
      <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
        <PageHead title="Platform" />
        <Notice tone="yellow" title="This page is for platform staff.">Your account has no platform access.</Notice>
      </div>
    );
  }
  const counties = list.data ?? [];

  return (
    <div className="page" style={{ maxWidth: 1400, margin: "0 auto" }}>
      <PageHead title="Platform"
        sub="Counties and how much they use. A county's applications stay closed to us unless its admin gives a time-limited support grant."
        actions={<><Link href="/platform/usage" className="btn btn--ghost">AI usage</Link><button className="btn btn--primary" onClick={() => { setNotice(""); setDialog({ kind: "county" }); }}>New county <Add size={16} aria-hidden /></button></>} />

      {notice && <Notice tone="green" title={notice} />}
      {me.error && !me.data && <LoadError what="your account" message={me.error} onRetry={me.reload} />}
      {list.error && !list.data && <LoadError what="counties" message={list.error} onRetry={list.reload} />}
      {(me.loading || list.loading) && !list.data && <TableSkeleton rows={4} cols={6} />}

      {list.data && (
        <section className="section" style={{ marginTop: 0 }}>
          <div className="section__head"><h2 className="section__title">Counties</h2><span className="section__aside count-line">{plural(counties.length, "county", "counties")}</span></div>
          <div className="tablewrap">
            <table className="dt">
              <thead>
                <tr>
                  <th>County</th><th>Admin</th><th className="num">Members</th><th className="num">Applications</th><th className="num">Versions</th>
                  <th className="num">Pages</th><th className="num">Findings</th><th className="num">Gemini calls</th><th>Last activity</th><th>Support access</th>
                </tr>
              </thead>
              <tbody>
                {counties.map((c, i) => (
                  <tr key={c.id} style={{ "--i": i } as React.CSSProperties}>
                    <td>{c.name}{c.state ? `, ${c.state}` : ""}<div className="helper">{c.slug} · since {fmtDate(c.created_at)}</div></td>
                    <td>
                      {c.admins > 0 && <span>{plural(c.admins, "admin")}</span>}
                      <button className="btn btn--ghost btn--sm" onClick={() => { setNotice(""); setDialog({ kind: "admin", county: c }); }}>
                        {c.admins > 0 ? "Invite another admin" : "Invite first admin"} <UserFollow size={16} aria-hidden />
                      </button>
                    </td>
                    <td className="num">{c.members.toLocaleString()}</td>
                    <td className="num">{c.projects.toLocaleString()}</td>
                    <td className="num">{c.versions.toLocaleString()}</td>
                    <td className="num">{c.pages.toLocaleString()}</td>
                    <td className="num">{c.findings.toLocaleString()}</td>
                    <td className="num" title={`${c.llm_tokens_in.toLocaleString()} tokens in, ${c.llm_tokens_out.toLocaleString()} out`}>{c.llm_calls.toLocaleString()}</td>
                    <td>{c.last_activity ? fmtDateTime(c.last_activity) : <span className="muted">None yet</span>}</td>
                    <td>
                      {c.my_grant_until ? <Tag tone="blue">You, until {fmtDateTime(c.my_grant_until)}</Tag>
                        : c.active_grants > 0 ? <Tag>{plural(c.active_grants, "grant")} to others</Tag> : <span className="muted">Closed</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {dialog?.kind === "county" && <CountyForm onClose={() => setDialog(null)} onDone={done} />}
      {dialog?.kind === "admin" && <AdminForm county={dialog.county} onClose={() => setDialog(null)} onDone={done} />}
    </div>
  );
}
