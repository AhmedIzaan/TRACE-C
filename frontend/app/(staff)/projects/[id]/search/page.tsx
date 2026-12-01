"use client";

import { Search } from "@/components/icons";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Empty, LoadError, Mono, PageHead, TableSkeleton, Tag } from "@/components/ui";
import { api, SearchHit } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { plural, splitHits } from "@/lib/format";
import { rowKeys } from "@/lib/rows";
import { useApi } from "@/lib/useApi";
import { Overlay, useViewer } from "@/lib/viewer";

const SOURCE: Record<SearchHit["source"], string> = { pdf: "PDF text", annotation: "PDF comment", ocr: "OCR", page: "Across blocks" };

function Results() {
  const { id, sheetByPage } = useProjectData();
  const viewer = useViewer();
  const router = useRouter();
  const params = useSearchParams();
  const q = params.get("q")?.trim() ?? "";
  const [draft, setDraft] = useState(q);
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => setDraft(q), [q]);

  const result = useApi<SearchHit[]>(q ? `p:${id}:search:${q}` : null, () => api.search(id, q));

  const open = (hit: SearchHit, n: number) => {
    const extra: Overlay[] = hit.boxes.map((box, i) => ({
      key: `hit:${i}`, layer: "hit", box, tone: "blue", label: `Match for “${q}”`, sub: undefined,
    }));
    setPicked(`${hit.page_id}-${hit.block_id}-${n}`);
    viewer.open(hit.page_id, { focus: extra.length ? "hit:0" : null, extra });
  };

  return (
    <div className="page">
      <PageHead title="Search" sub="Full-text search across every page: PDF text, PDF comments and OCR. Matches are boxed on the page." />
      <form className="tools" role="search" onSubmit={(e) => {
        e.preventDefault();
        const next = new URLSearchParams(params.toString());
        if (draft.trim()) next.set("q", draft.trim()); else next.delete("q");
        next.delete("p"); next.delete("f");
        router.replace(`?${next}`);
      }}>
        <div className="input-wrap" style={{ maxWidth: 560 }}>
          <Search size={16} aria-hidden />
          <input className="input input--search" value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="Search terms"
            placeholder="allowable bearing pressure, site class, a sheet number" />
        </div>
        <button className="btn btn--primary">Search</button>
        {result.data && <span className="count-line" aria-live="polite">{result.data.length ? plural(result.data.length, "match", "matches") : "No matches"}</span>}
      </form>

      {!q && <Empty title="Search every page of this application">Type a term above, or use the search box in the top bar. Try a sheet number, a soil term or a code section.</Empty>}
      {q && result.loading && !result.data && <TableSkeleton rows={6} cols={1} />}
      {result.error && !result.data && <LoadError what="search results" message={result.error} onRetry={result.reload} />}
      {result.data && result.data.length === 0 && <Empty scene="search" title={`Nothing matches “${q}”`}>Try fewer words or another spelling. Scanned pages are searched through OCR.</Empty>}

      {result.data && result.data.length > 0 && (
        <div className="tablewrap" onKeyDown={rowKeys}>
          {result.data.map((hit, n) => {
            const key = `${hit.page_id}-${hit.block_id}-${n}`;
            const sheet = sheetByPage.get(hit.page_id);
            return (
              <div key={key} className="hit enter-fade" data-row tabIndex={0} aria-current={picked === key && !!viewer.pageId ? "true" : undefined}
                style={{ animationDelay: `${Math.min(n, 12) * 20}ms` }} onClick={() => open(hit, n)}>
                <div className="hit__where">
                  {sheet?.number && <Mono>{sheet.number}</Mono>}
                  <b>{hit.file_name}</b><span className="muted">page {hit.page}</span>
                  <Tag tone={hit.source === "ocr" ? "yellow" : "gray"}>{SOURCE[hit.source]}</Tag>
                </div>
                <div>{splitHits(hit.snippet).map((p, i) => p.hit ? <mark key={i}>{p.text}</mark> : <span key={i}>{p.text}</span>)}</div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function SearchPage() {
  return <Suspense fallback={<div className="page"><TableSkeleton rows={4} cols={1} /></div>}><Results /></Suspense>;
}
