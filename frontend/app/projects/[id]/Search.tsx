"use client";

import { useState } from "react";
import { api, SearchHit } from "@/lib/api";

const SOURCE: Record<SearchHit["source"], string> = {
  pdf: "PDF text", annotation: "PDF comment", ocr: "OCR", page: "across blocks",
};

/** Snippet with the matched words (wrapped in [[ ]] by the API) shown in bold. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(\[\[.*?\]\])/g);
  return (
    <span>
      {parts.map((p, n) => (p.startsWith("[[") ? <b key={n}>{p.slice(2, -2)}</b> : <span key={n}>{p}</span>))}
    </span>
  );
}

/** Page preview with the matching lines boxed. Boxes are in PDF points; the preview is scaled to fit. */
function PagePreview({ hit }: { hit: SearchHit }) {
  const pad = 2;
  return (
    <div className="preview">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={api.previewUrl(hit.page_id)} alt={`${hit.file_name} page ${hit.page}`} />
      {hit.boxes.map((b, n) => (
        <div key={n} className="hitbox" style={{
          left: `${((b[0] - pad) / hit.width) * 100}%`, top: `${((b[1] - pad) / hit.height) * 100}%`,
          width: `${((b[2] - b[0] + 2 * pad) / hit.width) * 100}%`, height: `${((b[3] - b[1] + 2 * pad) / hit.height) * 100}%`,
        }} />
      ))}
    </div>
  );
}

export default function Search({ projectId }: { projectId: string }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [error, setError] = useState("");

  async function run(event: React.FormEvent) {
    event.preventDefault();
    if (!q.trim()) return;
    setError("");
    setOpen(null);
    try { setHits(await api.search(projectId, q)); } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="panel">
      <form className="row" onSubmit={run}>
        <input placeholder='Search all documents, e.g. allowable bearing pressure, "site class", S-201' value={q}
          onChange={(e) => setQ(e.target.value)} style={{ flex: 1 }} />
        <button>Search</button>
      </form>
      {error && <p className="error">{error}</p>}
      {hits && <p className="muted" style={{ fontSize: 13 }}>{hits.length ? `${hits.length} matches` : "No matches"}</p>}
      {hits?.map((hit, n) => (
        <div key={`${hit.page_id}-${hit.block_id}-${n}`} className="file">
          <div className="row" style={{ cursor: "pointer" }} onClick={() => setOpen(open === n ? null : n)}>
            <span className={`badge ${hit.source === "ocr" ? "warning" : "info"}`}>{SOURCE[hit.source]}</span>
            <b>{hit.file_name}</b><span className="muted">page {hit.page}</span>
          </div>
          <div style={{ fontSize: 14, marginTop: 4 }}><Snippet text={hit.snippet} /></div>
          {open === n && <PagePreview hit={hit} />}
        </div>
      ))}
    </div>
  );
}
