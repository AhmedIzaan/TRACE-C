"use client";

import { useEffect, useState } from "react";
import { Empty, LoadError, Notice, PageHead, Skeleton, Tag } from "@/components/ui";
import { api, type ChangeStatus } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { plural } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { useViewer } from "@/lib/viewer";

const TONE: Record<ChangeStatus, "gray" | "yellow" | "green" | "red"> = { unchanged: "gray", changed: "yellow", added: "green", removed: "red" };
const WORD: Record<ChangeStatus, string> = { unchanged: "Unchanged", changed: "Changed", added: "Added", removed: "Removed" };
const ORDER: Record<ChangeStatus, number> = { changed: 0, added: 1, removed: 2, unchanged: 3 };

/** What changed between two versions of the application (T7.3): the files by content, the sheets by number and the text on the page. Points the reviewer at what to look at again. */
export default function VersionsPage() {
  const { id, project } = useProjectData();
  const viewer = useViewer();
  const versions = useApi(`p:${id}:versions`, () => api.versions(id));
  const list = versions.data ?? [];
  const [from, setFrom] = useState(0);
  const [to, setTo] = useState(0);
  useEffect(() => {
    if (list.length >= 2 && !to) { setTo(list[list.length - 1].number); setFrom(list[list.length - 2].number); }
  }, [list, to]);
  const diff = useApi(from && to && from !== to ? `p:${id}:diff:${from}:${to}` : null, () => api.compareVersions(id, from, to));
  const d = diff.data;

  return (
    <div className="page" style={{ maxWidth: 1056 }}>
      <PageHead title="Versions" docTitle={project.data?.name ? `${project.data.name} versions` : "Versions"} sub="What changed between two versions of this application. Files are compared by their content; sheets by sheet number and the text on the page." />
      {versions.error && !versions.data && <LoadError what="the versions" message={versions.error} onRetry={versions.reload} />}
      {versions.data && list.length < 2 && <Empty title="Only one version">A second version appears when the applicant sends corrections.</Empty>}
      {list.length >= 2 && (
        <>
          <div className="tools">
            <label className="field" style={{ margin: 0 }}><span className="field__label">From</span>
              <select className="select" style={{ width: 160 }} value={from} onChange={(e) => setFrom(Number(e.target.value))}>{list.map((v) => <option key={v.number} value={v.number}>Version {v.number}</option>)}</select></label>
            <label className="field" style={{ margin: 0 }}><span className="field__label">To</span>
              <select className="select" style={{ width: 160 }} value={to} onChange={(e) => setTo(Number(e.target.value))}>{list.map((v) => <option key={v.number} value={v.number}>Version {v.number}</option>)}</select></label>
          </div>
          {from === to && <Notice tone="yellow" title="Pick two different versions" />}
          {diff.error && !d && <LoadError what="the comparison" message={diff.error} onRetry={diff.reload} />}
          {diff.loading && !d && <Skeleton h={160} />}
          {d && (
            <>
              <section className="section" aria-labelledby="vc-files">
                <div className="section__head"><h2 id="vc-files" className="section__title">Files</h2>
                  <span className="section__aside">{(["changed", "added", "removed", "unchanged"] as ChangeStatus[]).map((k) => `${d.summary.files[k]} ${k}`).join(" · ")}</span></div>
                <ul className="applist">
                  {[...d.files].sort((a, b) => ORDER[a.status] - ORDER[b.status]).map((f) => (
                    <li key={`${f.slot}:${f.name}`} className="applist__item">
                      <div className="applist__text"><span className="applist__name">{f.name}</span><span className="applist__meta">{f.slot.replace(/_/g, " ")}{f.pages_to ? ` · ${plural(f.pages_to, "page")}` : ""}</span></div>
                      <Tag tone={TONE[f.status]}>{WORD[f.status]}</Tag>
                    </li>
                  ))}
                </ul>
              </section>
              <section className="section" aria-labelledby="vc-sheets">
                <div className="section__head"><h2 id="vc-sheets" className="section__title">Sheets</h2>
                  <span className="section__aside">{d.sheets_ready ? (["changed", "added", "removed", "unchanged"] as ChangeStatus[]).map((k) => `${d.summary.sheets[k]} ${k}`).join(" · ") : "Not read yet"}</span></div>
                {!d.sheets_ready && <p className="helper">The sheets of one of these versions have not been read yet. They appear once extraction has run on both.</p>}
                {d.sheets_ready && (
                  <ul className="applist">
                    {[...d.sheets].sort((a, b) => ORDER[a.status] - ORDER[b.status] || a.key.localeCompare(b.key)).map((s) => (
                      <li key={s.key} className="applist__item">
                        <div className="applist__text">
                          <span className="applist__name">{s.key}</span>
                          <span className="applist__meta">
                            {s.title ?? "Untitled"}
                            {s.status === "changed" ? ` · ${[...(s.moved ?? []).map((m) => `${m} changed`), s.words_added ? `${s.words_added} new words` : "", s.words_removed ? `${s.words_removed} words gone` : ""].filter(Boolean).join(", ")}` : ""}
                          </span>
                        </div>
                        <Tag tone={TONE[s.status]}>{WORD[s.status]}</Tag>
                        {(s.page_id_to || s.page_id_from) && s.status !== "unchanged" && (
                          <button className="btn btn--ghost btn--sm" onClick={() => viewer.open((s.page_id_to ?? s.page_id_from)!, { focus: null })}>Open</button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}
        </>
      )}
    </div>
  );
}
