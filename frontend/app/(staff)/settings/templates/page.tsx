"use client";

import { useState } from "react";
import Modal from "@/components/Modal";
import { Empty, LoadError, Notice, PageHead, TableSkeleton, Tag } from "@/components/ui";
import { api, type CommentTemplate } from "@/lib/api";
import { useCounty } from "@/lib/county";
import { invalidate, useApi } from "@/lib/useApi";

/** The county's standard comments (T6.7, I2): wordings reviewers pick from, optionally about a code section; "make comment" uses them for findings that cite that section. */
export default function TemplatesPage() {
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const manage = !!access.data?.actions.includes("template.manage");
  const [q, setQ] = useState("");
  const list = useApi(`templates:${q}`, () => api.commentTemplates(q));
  const [editing, setEditing] = useState<CommentTemplate | "new" | null>(null);
  const [error, setError] = useState("");

  async function archive(t: CommentTemplate) {
    setError("");
    try { await api.archiveCommentTemplate(t.id); invalidate("templates:"); list.reload(); } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="page" style={{ maxWidth: 1056, margin: "0 auto" }}>
      <PageHead title="Standard comments" docTitle="Standard comments"
        sub="Wordings your reviewers use again and again. Link one to a code section and it is used when a finding cites that section."
        actions={manage ? <button className="btn btn--primary" onClick={() => setEditing("new")}>New standard comment</button> : undefined} />
      <div className="tools"><input className="input" style={{ maxWidth: 360 }} placeholder="Search" aria-label="Search" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      {error && <Notice tone="red" title="That did not go through">{error}</Notice>}
      {list.error && !list.data && <LoadError what="the standard comments" message={list.error} onRetry={list.reload} />}
      {list.loading && !list.data && <TableSkeleton rows={4} cols={3} />}
      {list.data && list.data.length === 0 && <Empty title="No standard comments">{manage ? "Add the first one." : "A county admin or review lead adds them."}</Empty>}
      {list.data && list.data.length > 0 && (
        <ul className="applist">
          {list.data.map((t) => (
            <li key={t.id} className="applist__item cm__item">
              <div className="applist__text">
                <span className="applist__name">{t.title}</span>
                <span className="cm__body">{t.body}</span>
                {t.code && <span className="rowflags"><Tag tone="blue">{t.code}{t.section ? ` ${t.section}` : ""}</Tag></span>}
              </div>
              {manage && <div className="cm__actions"><button className="btn btn--ghost btn--sm" onClick={() => setEditing(t)}>Edit</button><button className="btn btn--ghost btn--sm" onClick={() => archive(t)}>Archive</button></div>}
            </li>
          ))}
        </ul>
      )}
      {editing && <EditDialog t={editing === "new" ? null : editing} onClose={() => setEditing(null)} onDone={() => { setEditing(null); invalidate("templates:"); list.reload(); }} />}
    </div>
  );
}

function EditDialog({ t, onClose, onDone }: { t: CommentTemplate | null; onClose: () => void; onDone: () => void }) {
  const [title, setTitle] = useState(t?.title ?? "");
  const [body, setBody] = useState(t?.body ?? "");
  const [code, setCode] = useState(t?.code ?? "");
  const [section, setSection] = useState(t?.section ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setBusy(true); setError("");
    try {
      const fields = { title: title.trim(), body: body.trim(), code: code.trim() || null, section: section.trim() || null };
      await (t ? api.changeCommentTemplate(t.id, fields) : api.addCommentTemplate(fields));
      onDone();
    } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return (
    <Modal title={t ? "Edit the standard comment" : "New standard comment"} onClose={onClose}
      footer={<><button className="btn btn--ghost" onClick={onClose}>Cancel</button><button className="btn btn--primary" disabled={busy || !title.trim() || !body.trim()} onClick={save}>Save</button></>}>
      <label className="field"><span className="field__label">Title</span><input className="input" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} autoFocus /></label>
      <label className="field" style={{ marginTop: 12 }}><span className="field__label">Wording</span><textarea className="textarea" rows={5} maxLength={2000} value={body} onChange={(e) => setBody(e.target.value)} /></label>
      <div className="form-grid" style={{ marginTop: 12 }}>
        <label className="field"><span className="field__label">Code (optional, for example IBC)</span><input className="input" value={code} maxLength={20} onChange={(e) => setCode(e.target.value)} /></label>
        <label className="field"><span className="field__label">Section (optional)</span><input className="input" value={section} maxLength={40} onChange={(e) => setSection(e.target.value)} /></label>
      </div>
      {error && <Notice tone="red" title="Not saved">{error}</Notice>}
    </Modal>
  );
}
