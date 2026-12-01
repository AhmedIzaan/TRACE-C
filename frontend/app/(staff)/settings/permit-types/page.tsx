"use client";

import { Add, Upload } from "@/components/icons";
import Link from "next/link";
import { useRef, useState } from "react";
import Modal from "@/components/Modal";
import { Empty, LoadError, Notice, PageHead, TableSkeleton, Tag } from "@/components/ui";
import { api } from "@/lib/api";
import { fmtDate, plural } from "@/lib/format";
import { invalidate, useApi } from "@/lib/useApi";

/** New permit type: copy a starter template (the county edits it from there) or start blank. */
function NewType({ templates, onClose, onDone }: { templates: { key: string; name: string; description: string; slots: number }[]; onClose: () => void; onDone: (key: string) => void }) {
  const [template, setTemplate] = useState(templates[0]?.key ?? "");
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const picked = templates.find((t) => t.key === template);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const made = await api.createPermitType(template ? { template, ...(name ? { name } : {}), ...(key ? { key } : {}) } : { name, key });
      onDone(made.key);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal title="New permit type" onClose={onClose}
      footer={<>
        <button type="button" className="btn btn--ghost" onClick={onClose}>Cancel</button>
        <button type="submit" form="new-type" className="btn btn--primary" disabled={busy || (!template && (!name || !key))}>Create draft</button>
      </>}>
      <form id="new-type" className="modal__form" onSubmit={submit}>
        {error && <Notice tone="red" title={error} />}
        <label className="field">
          <span className="field__label">Start from</span>
          <select className="select" value={template} onChange={(e) => setTemplate(e.target.value)}>
            {templates.map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}
            <option value="">Blank (no form fields, no documents)</option>
          </select>
          <span className="helper">{picked ? `${picked.description} ${plural(picked.slots, "document slot")}. You edit your own copy; the template does not change.` : "An empty draft to fill in yourself."}</span>
        </label>
        <label className="field">
          <span className="field__label">Name {template && "(optional)"}</span>
          <input className="input" value={name} placeholder={picked?.name} required={!template} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">Key {template && "(optional)"}</span>
          <input className="input" value={key} placeholder={picked?.key ?? "commercial_building"} required={!template} pattern="[a-z][a-z0-9_]{1,59}" onChange={(e) => setKey(e.target.value)} />
          <span className="helper">Lower-case letters, digits and underscores. Applications name it, so it cannot change later.</span>
        </label>
      </form>
    </Modal>
  );
}

export default function PermitTypes() {
  const access = useApi("access", api.access);
  const actions = access.data?.actions ?? [];
  const read = actions.includes("config.read");
  const manage = actions.includes("config.manage");
  const list = useApi(read ? "permit-types" : null, api.permitTypes);
  const templates = useApi(manage ? "permit-types/templates" : null, api.configTemplates);
  const [dialog, setDialog] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);

  async function importFile(f: File | undefined) {
    if (!f) return;
    setError("");
    setNotice("");
    try {
      const made = await api.importPermitType(await f.text());
      invalidate("permit-types");
      setNotice(`Imported ${made.name} as a draft. Open it to review and publish.`);
    } catch (e) {
      setError((e as Error).message);
    }
    if (file.current) file.current.value = "";
  }

  if (access.data && !read) {
    return (
      <div className="page dashpage">
        <PageHead title="Permit types" />
        <Notice tone="yellow" title="You cannot see the configuration.">Staff of {access.data.county.name} can read permit types; county admins change them.</Notice>
      </div>
    );
  }
  const rows = list.data ?? [];

  return (
    <div className="page dashpage">
      <PageHead title="Permit types"
        sub={access.data ? `The kinds of permit ${access.data.county.name} accepts: each has a form, the documents it asks for and settings. Changes are drafts until published.` : undefined}
        actions={manage ? (
          <>
            <input ref={file} type="file" accept=".yaml,.yml,text/yaml" hidden onChange={(e) => importFile(e.target.files?.[0])} />
            <button className="btn btn--tertiary" onClick={() => file.current?.click()}>Import YAML <Upload size={16} aria-hidden /></button>
            <button className="btn btn--primary" onClick={() => { setNotice(""); setDialog(true); }}>New from template <Add size={16} aria-hidden /></button>
          </>
        ) : undefined} />
      {notice && <Notice tone="green" title={notice} />}
      {error && <Notice tone="red" title={error} />}
      {list.error && !list.data && <LoadError what="permit types" message={list.error} onRetry={list.reload} />}
      {(access.loading || list.loading) && !list.data && <TableSkeleton rows={3} cols={5} />}
      {list.data && rows.length === 0 && (
        <Empty title="No permit types yet">{manage ? "Create one from a starter template, then edit it to match how your county works." : "A county admin has not set up any permit type yet."}</Empty>
      )}
      {rows.length > 0 && (
        <div className="tablewrap" tabIndex={0} role="region" aria-label="Permit types">
          <table className="dt dt--stack">
            <thead><tr><th>Permit type</th><th>Published</th><th>Draft</th><th>Status</th></tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.id} style={{ "--i": i } as React.CSSProperties}>
                  <td><Link href={`/settings/permit-types/${r.key}`}>{r.name}</Link><div className="helper mono">{r.key}</div></td>
                  <td data-label="Published">{r.current ? <>Version {r.current.number}<div className="helper">{fmtDate(r.current.published_at)}</div></> : <span className="muted">Not published</span>}</td>
                  <td data-label="Draft">{r.draft ? <Tag tone="yellow">Draft {r.draft.number}</Tag> : <span className="muted">No changes waiting</span>}</td>
                  <td>{r.active ? <Tag tone="green">Accepting applications</Tag> : <Tag>Switched off</Tag>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {dialog && templates.data && (
        <NewType templates={templates.data} onClose={() => setDialog(false)}
          onDone={(key) => { invalidate("permit-types"); window.location.assign(`/settings/permit-types/${key}`); }} />
      )}
    </div>
  );
}
