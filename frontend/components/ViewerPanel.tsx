"use client";

import {
  ArrowLeft, ArrowRight, Close, Keyboard, Launch, Maximize, Minimize, WarningAlt, ZoomFit, ZoomIn, ZoomOut,
} from "@carbon/icons-react";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, Box, LinkRow, Sheet } from "@/lib/api";
import { useProjectData } from "@/lib/data";
import { sourceLabel } from "@/lib/format";
import { useQueue } from "@/lib/queue";
import { Layer, Overlay, useViewer } from "@/lib/viewer";
import { Checkbox, ConfidenceTag, Mono, Skeleton } from "./ui";

const LAYERS: { layer: Layer; label: string }[] = [
  { layer: "seal", label: "Seal" },
  { layer: "sheet", label: "Sheet label" },
  { layer: "unresolved", label: "Unresolved links" },
  { layer: "reference", label: "References" },
  { layer: "citation", label: "Citations" },
  { layer: "section", label: "Headings" },
  { layer: "note", label: "Notes" },
  { layer: "hit", label: "Search hits" },
  { layer: "unread", label: "Unread text" },
];
const TONE_OF: Record<Layer, Overlay["tone"]> = {
  seal: "green", sheet: "ink", unresolved: "red", reference: "blue", citation: "blue", section: "ink", note: "ink", hit: "blue", unread: "amber",
};
const MIN_ZOOM = 1;
const MAX_ZOOM = 5;
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
const glide = (): ScrollBehavior => (window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
const short = (text: string, n = 90) => (text.length > n ? `${text.slice(0, n).trimEnd()}…` : text);

function sheetRows(sheet: Sheet) {
  return Object.entries(sheet.sources).filter(([, v]) => v && (v.number || v.title)).map(([key, v]) => ({
    key, number: v?.number ?? null, title: v?.title ?? null,
  }));
}

export default function ViewerPanel({ pageId }: { pageId: string }) {
  const data = useProjectData();
  const viewer = useViewer();
  const queue = useQueue();
  const pathname = usePathname();
  const { pageById, sheetByPage, links, notes, sections, neighbours, checked, toggleChecked } = data;

  const page = pageById.get(pageId);
  const fileName = page ? data.fileNameOf(page) : "";
  const sheet = sheetByPage.get(pageId);
  const near = neighbours(pageId);

  // On the references list the unresolved links are the point, so resolved ones start hidden.
  const onRefs = pathname.endsWith("/references");
  const [layersOn, setLayersOn] = useState<Record<Layer, boolean>>(() => Object.fromEntries(
    LAYERS.map((l) => [l.layer, l.layer !== "unread" && !(onRefs && (l.layer === "reference" || l.layer === "citation"))])) as Record<Layer, boolean>);
  const [zoom, setZoom] = useState(1);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(0);
  const [retry, setRetry] = useState(0);
  const [hover, setHover] = useState<string | null>(null);
  const [reveal, setReveal] = useState(0);
  const [showKey, setShowKey] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);

  // ---- everything drawn on this page ----
  const { overlays, outgoing, incoming } = useMemo(() => {
    const list: Overlay[] = [];
    if (sheet) {
      if (sheet.number_box) list.push({ key: `number:${sheet.id}`, layer: "sheet", box: sheet.number_box, label: `Sheet number ${sheet.number ?? ""}`.trim(), tone: "ink" });
      if (sheet.title_box) list.push({ key: `title:${sheet.id}`, layer: "sheet", box: sheet.title_box, label: `Sheet title`, sub: sheet.title ?? undefined, tone: "ink" });
      if (sheet.seal_box) list.push({ key: `seal:${pageId}`, layer: "seal", box: sheet.seal_box, label: "Seal", tone: "green" });
    }
    const out: LinkRow[] = [];
    for (const l of links.data ?? []) {
      if (l.page_id !== pageId) continue;
      out.push(l);
      if (!l.box) continue;
      const isRef = l.kind === "reference";
      list.push({
        key: `link:${l.id}`, layer: l.resolved ? (isRef ? "reference" : "citation") : "unresolved", box: l.box, tone: l.resolved ? "blue" : "red",
        label: isRef ? l.text : "Report citation", sub: isRef
          ? (l.resolved ? `Goes to ${l.target ?? "sheet"}${l.to_page ? `, p. ${l.to_page}` : ""}` : `${l.target ?? "Target"} not found`)
          : (l.resolved ? short(l.text, 120) : `Cited report not in this submission. ${short(l.text, 100)}`),
      });
    }
    for (const n of notes.data ?? []) {
      if (n.page_id !== pageId || !n.box) continue;
      list.push({ key: `note:${n.id}`, layer: "note", box: n.box, tone: "ink",
        label: [n.heading, n.number].filter(Boolean).join(" ") || "Note", sub: short(n.text, 120) });
    }
    for (const s of sections.data ?? []) {
      if (s.page_id !== pageId || !s.box) continue;
      list.push({ key: `section:${s.id}`, layer: "section", box: s.box, tone: "ink", label: [s.number, s.title].filter(Boolean).join(" "), sub: `Section, level ${s.level}` });
    }
    (page?.unread ?? []).forEach((u, i) => list.push({ key: `unread:${i}`, layer: "unread", box: u.box, tone: "amber", label: "Text OCR could not read", sub: `Confidence ${u.conf}` }));
    list.push(...viewer.extra.filter((o) => o.key.startsWith("hit:")));

    const inc = (links.data ?? []).filter((l) => l.kind === "reference" && l.resolved && l.to_page === page?.number
      && (l.to_file ?? l.file_name) === fileName && l.page_id !== pageId);
    return { overlays: list, outgoing: out, incoming: inc };
  }, [sheet, links.data, notes.data, sections.data, page, pageId, fileName, viewer.extra]);

  const selected = overlays.find((o) => o.key === viewer.focus) ?? null;
  const visible = overlays.filter((o) => layersOn[o.layer]);
  const present = LAYERS.filter((l) => overlays.some((o) => o.layer === l.layer));

  // ---- the list being worked through: where am I, and what is next ----
  const at = queue.findIndex((i) => i.pageId === pageId && (!i.exact || i.focus === viewer.focus));
  const current = at >= 0 ? queue[at] : null;
  const step = useCallback((d: number) => {
    const to = queue[at + d];
    if (to) viewer.open(to.pageId, { focus: to.focus });
  }, [queue, at, viewer]);
  const tickAndNext = useCallback(() => {
    if (!current) return;
    const next = queue[at + 1];
    if (!checked.has(current.id)) toggleChecked(current.id);
    if (next) viewer.open(next.pageId, { focus: next.focus });
  }, [current, queue, at, checked, toggleChecked, viewer]);

  // ---- zoom and reveal ----
  const goZoom = useCallback((z: number) => setZoom(clamp(Number(z.toFixed(2)), MIN_ZOOM, MAX_ZOOM)), []);

  useEffect(() => { setLoaded(false); setFailed(0); setZoom(1); setHover(null); stage.current?.scrollTo({ left: 0, top: 0 }); }, [pageId]);

  const aim = useRef<Box | null>(null);

  useEffect(() => {
    if (!selected || !page || !loaded) return;
    const width = (selected.box[2] - selected.box[0]) / page.width;
    aim.current = selected.box;
    // Enough zoom to see the box clearly while the page around it stays readable.
    setZoom(clamp(Number((0.3 / Math.max(width, 0.01)).toFixed(2)), MIN_ZOOM, 3));
    setReveal((n) => n + 1);
    // Re-aim only when the focused item or the loaded page changes, not on every data refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.key, loaded, pageId]);

  // After the zoom has been painted at its new size, centre the box. Waits for the width to match
  // the zoom, so it never measures a stale layout.
  useLayoutEffect(() => {
    const box = aim.current;
    const el = stage.current;
    const frame = inner.current;
    if (!box || !page || !el || !frame) return;
    if (Math.abs(frame.offsetWidth - el.clientWidth * zoom) > 2) return;
    const cx = ((box[0] + box[2]) / 2 / page.width) * frame.offsetWidth;
    const cy = ((box[1] + box[3]) / 2 / page.height) * frame.offsetHeight;
    el.scrollTo({ left: cx - el.clientWidth / 2, top: cy - el.clientHeight / 2, behavior: glide() });
    aim.current = null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoom, reveal]);

  // ---- keyboard ----
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select") || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "Escape") viewer.close();
      else if (e.key === "+" || e.key === "=") goZoom(zoom * 1.25);
      else if (e.key === "-") goZoom(zoom / 1.25);
      else if (e.key === "0") { goZoom(1); stage.current?.scrollTo({ left: 0, top: 0, behavior: glide() }); }
      else if (e.key === "," && near.prev) viewer.open(near.prev);
      else if (e.key === "." && near.next) viewer.open(near.next);
      else if (e.key === "n") step(1);
      else if (e.key === "p") step(-1);
      else if (e.key === "c" && current && !t.closest("[data-row]")) toggleChecked(current.id);
      else if (e.key === "?") setShowKey((s) => !s);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [viewer, goZoom, zoom, near.prev, near.next, step, current, toggleChecked]);

  // ---- drag to pan ----
  const onPointerDown = (e: React.PointerEvent) => {
    const el = stage.current;
    if (!el || e.button !== 0) return;
    drag.current = { x: e.clientX, y: e.clientY, left: el.scrollLeft, top: el.scrollTop, moved: false };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    const el = stage.current;
    if (!d || !el) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) > 4) { d.moved = true; el.setPointerCapture(e.pointerId); el.dataset.panning = "true"; }
    if (d.moved) el.scrollTo({ left: d.left - dx, top: d.top - dy });
  };
  const onPointerUp = () => {
    const d = drag.current;
    if (stage.current) delete stage.current.dataset.panning;
    window.setTimeout(() => { if (drag.current === d) drag.current = null; }, 0);
  };

  const jump = (target: string | undefined, focus?: string) => { if (target) viewer.open(target, { focus: focus ?? null }); };
  const targetOf = (l: LinkRow) => {
    if (l.kind === "reference") return l.to_page ? data.pageIdAt(l.to_file ?? l.file_name, l.to_page) : undefined;
    const doc = l.to_document_id ? data.documentById.get(l.to_document_id) : undefined;
    return doc ? data.pageIdAt(doc.file_name, doc.first_page) : undefined;
  };

  const pct = (box: Box, w: number, h: number) => {
    const pad = 2;
    return {
      left: `${((box[0] - pad) / w) * 100}%`, top: `${((box[1] - pad) / h) * 100}%`,
      width: `${((box[2] - box[0] + 2 * pad) / w) * 100}%`, height: `${((box[3] - box[1] + 2 * pad) / h) * 100}%`,
    };
  };

  const title = sheet?.number ? <><Mono>{sheet.number}</Mono> <span className="viewer__title-text">{sheet.title}</span></> : <span className="viewer__title-text">{fileName || "Page"}</span>;
  const rows = sheet ? sheetRows(sheet) : [];
  const differs = !!sheet && rows.some((r) => (r.number && r.number !== sheet.number) || (r.title && r.title.toLowerCase() !== (sheet.title ?? "").toLowerCase()));

  return (
    <div className="viewer__inner">
      <div className="viewer__head">
        <div className="viewer__heading">
          <div className="viewer__title">{page ? title : <Skeleton w={180} h={16} />}</div>
          <div className="helper">{page ? `${fileName} · page ${page.number}${near.total ? ` of ${near.total}` : ""}` : " "}</div>
        </div>
        <button className="btn btn--icon" onClick={() => near.prev && viewer.open(near.prev)} disabled={!near.prev} aria-label="Previous page (,)" title="Previous page ,"><ArrowLeft size={16} /></button>
        <button className="btn btn--icon" onClick={() => near.next && viewer.open(near.next)} disabled={!near.next} aria-label="Next page (.)" title="Next page ."><ArrowRight size={16} /></button>
        <button className="btn btn--icon viewer__expand" onClick={viewer.toggleExpanded} aria-label={viewer.expanded ? "Shrink viewer" : "Widen viewer"} title={viewer.expanded ? "Shrink viewer" : "Widen viewer"}>
          {viewer.expanded ? <Minimize size={16} /> : <Maximize size={16} />}
        </button>
        <button className="btn btn--icon" onClick={viewer.close} aria-label="Close viewer (Esc)" title="Close  Esc"><Close size={16} /></button>
      </div>

      {current && (
        <div className="viewer__queue">
          <span className="helper" aria-live="polite">Item {at + 1} of {queue.length}</span>
          <div className="spacer" />
          <button className="btn btn--ghost btn--sm" onClick={() => step(-1)} disabled={at <= 0} title="Previous item  p">Previous <kbd>p</kbd></button>
          <button className="btn btn--ghost btn--sm" onClick={() => step(1)} disabled={at >= queue.length - 1} title="Next item  n">Next <kbd>n</kbd></button>
          <button className="btn btn--primary btn--sm" onClick={tickAndNext} title="Tick this item and open the next  (c ticks without moving)">
            {checked.has(current.id) ? "Checked, next" : "Mark checked and next"}
          </button>
        </div>
      )}

      <div className="viewer__bar">
        <div className="viewer__zoom" role="group" aria-label="Zoom">
          <button className="btn btn--icon" onClick={() => goZoom(zoom / 1.25)} disabled={zoom <= MIN_ZOOM} aria-label="Zoom out (-)" title="Zoom out  -"><ZoomOut size={16} /></button>
          <span className="viewer__zoomval mono" aria-live="polite">{Math.round(zoom * 100)}%</span>
          <button className="btn btn--icon" onClick={() => goZoom(zoom * 1.25)} disabled={zoom >= MAX_ZOOM} aria-label="Zoom in (+)" title="Zoom in  +"><ZoomIn size={16} /></button>
          <button className="btn btn--icon" onClick={() => { goZoom(1); stage.current?.scrollTo({ left: 0, top: 0, behavior: glide() }); }} aria-label="Fit width (0)" title="Fit width  0"><ZoomFit size={16} /></button>
          <button className="btn btn--icon" aria-pressed={showKey} onClick={() => setShowKey((s) => !s)} aria-label="Key and shortcuts (?)" title="Key and shortcuts  ?"><Keyboard size={16} /></button>
        </div>
        <div className="viewer__layers" role="group" aria-label="Show on page">
          {present.map(({ layer, label }) => (
            <button key={layer} className="chip" data-tone={TONE_OF[layer]} data-layer-key={layer} aria-pressed={layersOn[layer]}
              onClick={() => setLayersOn((s) => ({ ...s, [layer]: !s[layer] }))}>
              <span className="chip__swatch" aria-hidden />{label}
              <span className="chip__n">{overlays.filter((o) => o.layer === layer).length}</span>
            </button>
          ))}
        </div>
      </div>

      {showKey && (
        <div className="vkey">
          <div>
            <h2>Boxes on the page</h2>
            <dl>
              <dt><span className="sw" style={{ borderColor: "var(--green)" }} />Seal</dt><dd>where a seal was found</dd>
              <dt><span className="sw" />Label, note, heading</dt><dd>what the system read here</dd>
              <dt><span className="sw" style={{ borderColor: "var(--select-line)" }} />Resolved link</dt><dd>points at a real target</dd>
              <dt><span className="sw" style={{ borderColor: "var(--red)" }} />Unresolved link</dt><dd>target not found: check it</dd>
              <dt><span className="sw" style={{ borderColor: "var(--yellow-icon)", borderStyle: "dashed" }} />Unread text</dt><dd>OCR could not read it</dd>
            </dl>
            <p style={{ marginTop: 8 }} className="helper">Confidence shows how well a sheet&apos;s sources agree. Flags say what did not.</p>
          </div>
          <div>
            <h2>Keys</h2>
            <dl>
              <dt><kbd>n</kbd> <kbd>p</kbd></dt><dd>next, previous item</dd>
              <dt><kbd>c</kbd></dt><dd>tick this item</dd>
              <dt><kbd>,</kbd> <kbd>.</kbd></dt><dd>previous, next page</dd>
              <dt><kbd>+</kbd> <kbd>-</kbd> <kbd>0</kbd></dt><dd>zoom, fit</dd>
              <dt><kbd>↑</kbd> <kbd>↓</kbd></dt><dd>move in the list (after opening one)</dd>
              <dt><kbd>/</kbd></dt><dd>search</dd>
              <dt><kbd>Esc</kbd></dt><dd>close</dd>
            </dl>
          </div>
        </div>
      )}

      <div className="stage" ref={stage} tabIndex={0} role="region" aria-label="Page image. Arrow keys scroll."
        onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
        {page ? (
          <div className="stage__inner" ref={inner} style={{ width: `${zoom * 100}%`, aspectRatio: `${page.preview_width ?? page.width} / ${page.preview_height ?? page.height}` }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`${api.previewUrl(pageId)}${retry ? `?retry=${retry}` : ""}`} alt={`${fileName} page ${page.number}`} draggable={false}
              className="stage__img" data-loaded={loaded} onLoad={() => setLoaded(true)} onError={() => setFailed(retry + 1)} />
            {!loaded && !failed && <div className="skeleton stage__skel" aria-hidden />}
            {failed > 0 && !loaded && (
              <div className="stage-error" role="alert">
                <strong>The page image did not load.</strong>
                <span className="helper">The list on this page still works. Check that the backend is running.</span>
                <button className="btn btn--tertiary btn--sm" onClick={() => { setFailed(0); setRetry((n) => n + 1); }}>Try again</button>
              </div>
            )}
            {loaded && visible.map((o) => (
              <button key={o.key} type="button" className="ov" data-tone={o.tone} data-layer={o.layer}
                data-selected={o.key === viewer.focus} data-hover={o.key === hover}
                style={pct(o.box, page.width, page.height)} tabIndex={o.key === viewer.focus ? 0 : -1}
                onPointerEnter={() => setHover(o.key)} onPointerLeave={() => setHover(null)}
                onClick={() => { if (!drag.current?.moved) viewer.focusOn(o.key === viewer.focus ? null : o.key); }}
                aria-label={o.label}>
                {(o.key === viewer.focus || o.key === hover) && <span className="ov__tip">{short(o.label, 60)}</span>}
              </button>
            ))}
          </div>
        ) : <div className="skeleton stage__skel" style={{ position: "relative", aspectRatio: "3 / 2" }} />}
      </div>

      <div className="onpage">
        <div className="onpage__scroll">
          {sheet && (
            <section className="onpage__group">
              <div className="onpage__head">
                <h2>Sheet</h2>
                <ConfidenceTag level={sheet.confidence} />
                <div className="spacer" />
                <Checkbox label="Mark as checked" checked={checked.has(`sheet:${sheet.id}`)} onChange={() => toggleChecked(`sheet:${sheet.id}`)} />
              </div>
              {sheet.flags.length > 0 && (
                <ul className="flaglist">
                  {sheet.flags.map((f, i) => <li key={i}><WarningAlt size={16} aria-hidden /> {f}</li>)}
                </ul>
              )}
              <details className="sheet-more" open={differs}>
                <summary>{differs ? "Sources disagree" : "Compare sources"} ({rows.length})</summary>
                <table className="mini">
                  <thead><tr><th>Source</th><th>Number</th><th>Title</th></tr></thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.key}>
                        <td>{sourceLabel(r.key)}</td>
                        <td className={r.number && r.number !== sheet.number ? "differs" : ""}><Mono>{r.number ?? "–"}</Mono></td>
                        <td className={r.title && r.title.toLowerCase() !== (sheet.title ?? "").toLowerCase() ? "differs" : ""}>{r.title ?? "–"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
              <p className="helper" style={{ marginTop: 8 }}>
                {sheet.seal ? "A seal was found on this sheet." : "No seal found on this sheet."}
              </p>
            </section>
          )}

          {LAYERS.filter((l) => l.layer !== "sheet").map(({ layer, label }) => {
            const items = overlays.filter((o) => o.layer === layer);
            if (!items.length) return null;
            return (
              <section className="onpage__group" key={layer}>
                <div className="onpage__head"><h2>{label}</h2><span className="helper">{items.length}</span></div>
                <ul className="entlist">
                  {items.map((o) => {
                    const link = o.key.startsWith("link:") ? outgoing.find((l) => `link:${l.id}` === o.key) : undefined;
                    const target = link ? targetOf(link) : undefined;
                    return (
                      <li key={o.key} className="ent" data-tone={o.tone} data-selected={o.key === viewer.focus} data-hover={o.key === hover}
                        onPointerEnter={() => setHover(o.key)} onPointerLeave={() => setHover(null)}>
                        <button className="ent__main" onClick={() => viewer.focusOn(o.key)}>
                          <span className="ent__swatch" aria-hidden />
                          <span className="ent__text">
                            <span className="ent__label">{short(o.label, 80)}</span>
                            {o.sub && <span className="ent__sub">{o.sub}</span>}
                          </span>
                        </button>
                        {target && (
                          <button className="btn btn--ghost btn--sm" onClick={() => jump(target)} title="Open the target page">
                            Go <Launch size={16} aria-hidden />
                          </button>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </section>
            );
          })}

          {incoming.length > 0 && (
            <section className="onpage__group">
              <div className="onpage__head"><h2>Referenced from</h2><span className="helper">{incoming.length}</span></div>
              <ul className="entlist">
                {incoming.map((l) => {
                  const from = data.pageIdAt(l.file_name, l.page);
                  const fromSheet = from ? sheetByPage.get(from) : undefined;
                  return (
                    <li key={l.id} className="ent" data-tone="blue">
                      <button className="ent__main" onClick={() => jump(from, `link:${l.id}`)}>
                        <span className="ent__swatch" aria-hidden />
                        <span className="ent__text">
                          <span className="ent__label">{fromSheet?.number ? `Sheet ${fromSheet.number}` : `${l.file_name} p. ${l.page}`}</span>
                          <span className="ent__sub">{l.text}</span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}

          {!overlays.length && !incoming.length && !sheet && page && (
            <p className="helper onpage__empty">Nothing was extracted from this page{page.ocr === "full" ? " (scanned, read by OCR)" : ""}.</p>
          )}
        </div>
      </div>
    </div>
  );
}
