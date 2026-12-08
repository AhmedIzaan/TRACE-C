"use client";

import {
  AddComment, ArrowLeft, ArrowRight, ChevronDown, Close, Keyboard, Launch, Maximize, Minimize, WarningAlt, ZoomArea, ZoomFit, ZoomIn, ZoomOut,
} from "@/components/icons";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, Box, LinkRow, Sheet } from "@/lib/api";
import MarkupDialog from "@/components/MarkupDialog";
import { useCounty } from "@/lib/county";
import { useProjectData } from "@/lib/data";
import { useApi } from "@/lib/useApi";
import { describeFlag, sheetFlags } from "@/lib/flags";
import { sourceLabel } from "@/lib/format";
import { useQueue } from "@/lib/queue";
import { REF_STATUS, refSentence, refStatus } from "@/lib/refs";
import { fmtSealDate, sealsOf, sealWho } from "@/lib/seals";
import { factProblem, factValue, topicInfo } from "@/lib/topics";
import { Layer, Overlay, useViewer } from "@/lib/viewer";
import { Checkbox, ConfidenceTag, Mono, Skeleton, Tag } from "./ui";

const LAYERS: { layer: Layer; label: string }[] = [
  { layer: "unresolved", label: "To check" },
  { layer: "seal", label: "Seals" },
  { layer: "fact", label: "Design values" },
  { layer: "view", label: "Views" },
  { layer: "table", label: "Tables" },
  { layer: "image", label: "Images" },
  { layer: "area", label: "Other areas" },
  { layer: "reference", label: "References" },
  { layer: "citation", label: "Citations" },
  { layer: "sheet", label: "Sheet label" },
  { layer: "section", label: "Headings" },
  { layer: "note", label: "Notes" },
  { layer: "hit", label: "Search hits" },
  { layer: "unread", label: "Unread text" },
];
// Region kinds drawn as images or plain areas (views, tables, notes and seals have their own layers).
const AREA: Record<string, string> = {
  image: "Image", title_block: "Title block", legend: "Legend", key_plan: "Key plan", revision_block: "Revisions", other: "Area",
};
const MIN_ZOOM = 1;
const MAX_ZOOM = 10;
const OFF_BY_DEFAULT: Layer[] = ["unread", "table", "area"];
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
const glide = (): ScrollBehavior => (window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
const short = (text: string, n = 90) => (text.length > n ? `${text.slice(0, n).trimEnd()}…` : text);

function sheetRows(sheet: Sheet) {
  return Object.entries(sheet.sources)
    .filter((e): e is [string, { number?: string | null; title?: string | null }] => !!e[1] && typeof e[1] === "object" && !Array.isArray(e[1]))
    .filter(([, v]) => typeof v.number === "string" || typeof v.title === "string")
    .filter(([, v]) => v.number || v.title)
    .map(([key, v]) => ({ key, number: v.number ?? null, title: v.title ?? null }));
}

export default function ViewerPanel({ pageId }: { pageId: string }) {
  const data = useProjectData();
  const viewer = useViewer();
  const queue = useQueue();
  const pathname = usePathname();
  const { pageById, sheetByPage, links, notes, sections, regions, facts, neighbours, checked, toggleChecked, linkTarget, sealFlag, linkFinding } = data;

  const page = pageById.get(pageId);
  const fileName = page ? data.fileNameOf(page) : "";
  const sheet = sheetByPage.get(pageId);
  const near = neighbours(pageId);

  // Where the reviewer came from decides what starts hidden: on the references list, resolved links are noise.
  const onRefs = pathname.endsWith("/references");
  const [layersOn, setLayersOn] = useState<Record<Layer, boolean>>(() => Object.fromEntries(
    LAYERS.map((l) => [l.layer, !OFF_BY_DEFAULT.includes(l.layer) && !(onRefs && (l.layer === "reference" || l.layer === "citation"))])) as Record<Layer, boolean>);
  const [zoom, setZoom] = useState(1);
  const [fitW, setFitW] = useState(0);
  // Which image has arrived, and which one failed, by address. An already-downloaded page can finish before any effect runs, so a
  // "loaded" flag cleared on page change would stay false for ever; comparing addresses has no order to get wrong.
  const [arrived, setArrived] = useState("");
  const [broken, setBroken] = useState("");
  const [retry, setRetry] = useState(0);
  const src = `${api.previewUrl(pageId)}${retry ? `&retry=${retry}` : ""}`;
  const loaded = arrived === src;
  const failed = broken === src;
  const [hover, setHover] = useState<string | null>(null);
  const [reveal, setReveal] = useState(0);
  const [showKey, setShowKey] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);
  // Mark up (T6.4, I3): draw a box or click a pin on the sheet and write a comment about that spot.
  const { active } = useCounty();
  const access = useApi(active ? `access:${active.slug}` : null, api.access);
  const mayMark = !!access.data?.actions.includes("comment.write") && data.project.data?.state === "in_review";
  const [marking, setMarking] = useState(false);
  const [draft, setDraft] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const [marked, setMarked] = useState<Box | null>(null);
  const markDrag = useRef<{ x: number; y: number } | null>(null);
  // The same mark-up with the keyboard (T10.4): arrows move a cursor (Shift: ten times as far), Enter starts a box and Enter again ends it (twice in a row marks a single spot), Escape cancels.
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const [anchor, setAnchor] = useState<{ x: number; y: number } | null>(null);
  const [said, setSaid] = useState("");
  const spot = (e: React.PointerEvent) => {
    const r = inner.current?.getBoundingClientRect();
    if (!r || !page || r.width === 0) return null;
    return { x: ((e.clientX - r.left) / r.width) * page.width, y: ((e.clientY - r.top) / r.height) * page.height };
  };
  const here = (data.comments.data ?? []).filter((c) => !c.resolved_at && c.evidence.some((x) => x.source === "markup" && x.page_id === pageId));

  const aspect = page ? (page.preview_width ?? page.width) / (page.preview_height ?? page.height) : 1.5;

  // 100% is the whole sheet in view: as wide as the stage allows without growing taller than it.
  useLayoutEffect(() => {
    const el = stage.current;
    if (!el) return;
    const measure = () => setFitW(Math.max(0, Math.min(el.clientWidth, el.clientHeight * aspect)));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [aspect]);

  // ---- everything drawn on this page ----
  const { overlays, outgoing, incoming } = useMemo(() => {
    const list: Overlay[] = [];
    // Images and the sheet's other areas first, so the smaller boxes drawn later sit on top of them and stay clickable.
    for (const r of regions.data ?? []) {
      if (r.page_id !== pageId || !r.box || !(r.kind in AREA)) continue;
      const title = typeof r.info.title === "string" && r.info.title ? r.info.title : r.label;
      const what = typeof r.info.description === "string" ? r.info.description : undefined;
      list.push({
        key: `area:${r.id}`, layer: r.kind === "image" ? "image" : "area", box: r.box, tone: "ink",
        label: title ? `${AREA[r.kind]}: ${title}` : AREA[r.kind], sub: what,
      });
    }
    if (sheet) {
      if (sheet.number_box) list.push({ key: `number:${sheet.id}`, layer: "sheet", box: sheet.number_box, label: `Sheet number ${sheet.number ?? ""}`.trim(), tone: "ink" });
      if (sheet.title_box) list.push({ key: `title:${sheet.id}`, layer: "sheet", box: sheet.title_box, label: `Sheet title`, sub: sheet.title ?? undefined, tone: "ink" });
      const seals = sealsOf(sheet);
      if (seals.some((s) => s.box)) {
        seals.forEach((s, i) => s.box && list.push({
          key: `seal:${pageId}:${i}`, layer: "seal", box: s.box, tone: sealFlag(pageId, s.box) ? "red" : "green",
          label: sealFlag(pageId, s.box) ? "Expired seal" : "Seal",
          sub: `${sealWho(s)}${s.expiry ? `, expires ${fmtSealDate(s.expiry)}` : ""}`,
        }));
      } else if (sheet.seal_box) list.push({ key: `seal:${pageId}`, layer: "seal", box: sheet.seal_box, label: "Seal", tone: "green" });
    }
    const out: LinkRow[] = [];
    for (const l of links.data ?? []) {
      if (l.page_id !== pageId) continue;
      out.push(l);
      if (!l.box) continue;
      if (l.kind === "reference") {
        const meta = REF_STATUS[refStatus(l)];
        const todo = !!linkFinding(l);
        list.push({
          key: `link:${l.id}`, layer: todo ? "unresolved" : "reference", box: l.box,
          tone: !todo ? "blue" : meta.tone === "red" ? "red" : "amber",
          label: l.text, sub: refSentence(l, (n) => `p. ${n}`).text,
        });
      } else {
        list.push({
          key: `link:${l.id}`, layer: l.resolved ? "citation" : "unresolved", box: l.box, tone: l.resolved ? "blue" : "amber",
          label: "Report citation", sub: l.resolved ? short(l.text, 120) : `Report not in this submission. ${short(l.text, 100)}`,
        });
      }
    }
    for (const n of notes.data ?? []) {
      if (n.page_id !== pageId || !n.box) continue;
      list.push({ key: `note:${n.id}`, layer: "note", box: n.box, tone: "ink",
        label: [n.heading, n.number].filter(Boolean).join(" ") || "Note", sub: short(n.text, 120) });
    }
    for (const r of regions.data ?? []) {
      if (r.page_id !== pageId || (r.kind !== "view" && r.kind !== "table" && r.kind !== "notes")) continue;
      const title = r.info.title && r.info.title !== r.label ? r.info.title : null;
      list.push({
        key: `view:${r.id}`, layer: r.kind === "notes" ? "note" : r.kind, box: r.box, tone: "ink",
        label: r.kind === "table" ? r.label || "Table" : r.kind === "notes" ? `${r.label || "Notes"} (notes block)` : `Detail ${r.label ?? ""}`.trim(),
        sub: [title, r.info.scale && `Scale ${r.info.scale}`, r.kind === "table" && r.info.table && `${r.info.table.rows.length} rows`].filter(Boolean).join(" · ") || undefined,
      });
    }
    for (const f of facts.data ?? []) {
      if (f.page_id !== pageId || !f.box) continue;
      list.push({ key: `fact:${f.id}`, layer: "fact", box: f.box, tone: f.ok ? "ink" : "amber",
        label: `${topicInfo(f.topic).label}: ${factValue(f)}`, sub: factProblem(f) ?? short(f.quote.replace(/\s+/g, " "), 120) });
    }
    for (const s of sections.data ?? []) {
      if (s.page_id !== pageId || !s.box) continue;
      list.push({ key: `section:${s.id}`, layer: "section", box: s.box, tone: "ink", label: [s.number, s.title].filter(Boolean).join(" "), sub: `Section, level ${s.level}` });
    }
    (page?.unread ?? []).forEach((u, i) => list.push({ key: `unread:${i}`, layer: "unread", box: u.box, tone: "amber", label: "Text OCR could not read", sub: `Confidence ${u.conf}` }));
    list.push(...viewer.extra.filter((o) => o.key.startsWith("hit:")));

    const inc = (links.data ?? []).filter((l) => l.kind === "reference" && l.to_page === page?.number
      && (l.to_file ?? l.file_name) === fileName && l.page_id !== pageId);
    return { overlays: list, outgoing: out, incoming: inc };
  }, [sheet, links.data, notes.data, regions.data, facts.data, sections.data, page, pageId, fileName, viewer.extra, sealFlag, linkFinding]);

  const selected = overlays.find((o) => o.key === viewer.focus) ?? null;
  const visible = overlays.filter((o) => layersOn[o.layer] || o.key === viewer.focus);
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
  const aim = useRef<Box | null>(null);

  useEffect(() => { setZoom(1); setHover(null); stage.current?.scrollTo({ left: 0, top: 0 }); }, [pageId]);

  /** Come in close on the focused box: it fills about a third of the stage width. */
  const zoomToItem = useCallback(() => {
    const el = stage.current;
    if (!selected || !page || !el || !fitW) return;
    const frac = Math.max((selected.box[2] - selected.box[0]) / page.width, 0.005);
    aim.current = selected.box;
    setZoom(clamp(Number(((el.clientWidth * 0.34) / frac / fitW).toFixed(2)), MIN_ZOOM, MAX_ZOOM));
    setReveal((n) => n + 1);
  }, [selected, page, fitW]);

  // The sheet stays whole; the box just pulses. A box that is off by default gets its layer turned on.
  useEffect(() => {
    if (!selected) return;
    setLayersOn((s) => (s[selected.layer] ? s : { ...s, [selected.layer]: true }));
    // Only when the focused item changes, not on every data refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.key]);

  // After the zoom has been painted at its new size, centre the box.
  useLayoutEffect(() => {
    const box = aim.current;
    const el = stage.current;
    const frame = inner.current;
    if (!box || !page || !el || !frame) return;
    if (Math.abs(frame.offsetWidth - fitW * zoom) > 2) return;
    const cx = ((box[0] + box[2]) / 2 / page.width) * frame.offsetWidth;
    const cy = ((box[1] + box[3]) / 2 / page.height) * frame.offsetHeight;
    el.scrollTo({ left: cx - el.clientWidth / 2, top: cy - el.clientHeight / 2, behavior: glide() });
    aim.current = null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoom, reveal, fitW]);

  // ---- keyboard ----
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select") || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "Escape") viewer.close();
      else if (e.key === "+" || e.key === "=") goZoom(zoom * 1.25);
      else if (e.key === "-") goZoom(zoom / 1.25);
      else if (e.key === "0") { goZoom(1); stage.current?.scrollTo({ left: 0, top: 0, behavior: glide() }); }
      else if (e.key === "z") zoomToItem();
      else if (e.key === "," && near.prev) viewer.open(near.prev);
      else if (e.key === "." && near.next) viewer.open(near.next);
      else if (e.key === "n") step(1);
      else if (e.key === "p") step(-1);
      else if (e.key === "c" && current && !t.closest("[data-row]")) toggleChecked(current.id);
      else if (e.key === "?") setShowKey((s) => !s);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [viewer, goZoom, zoom, zoomToItem, near.prev, near.next, step, current, toggleChecked]);

  // ---- drag to pan ----
  const onPointerDown = (e: React.PointerEvent) => {
    const el = stage.current;
    if (!el || e.button !== 0) return;
    if (marking) {
      const p = spot(e);
      if (p) { markDrag.current = p; setDraft({ x0: p.x, y0: p.y, x1: p.x, y1: p.y }); el.setPointerCapture(e.pointerId); }
      return;
    }
    drag.current = { x: e.clientX, y: e.clientY, left: el.scrollLeft, top: el.scrollTop, moved: false };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    if (marking) {
      const p = spot(e);
      if (markDrag.current && p) setDraft({ x0: markDrag.current.x, y0: markDrag.current.y, x1: p.x, y1: p.y });
      return;
    }
    const d = drag.current;
    const el = stage.current;
    if (!d || !el) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) > 4) { d.moved = true; el.setPointerCapture(e.pointerId); el.dataset.panning = "true"; }
    if (d.moved) el.scrollTo({ left: d.left - dx, top: d.top - dy });
  };
  const onPointerUp = () => {
    if (marking) {
      if (draft) setMarked([Math.min(draft.x0, draft.x1), Math.min(draft.y0, draft.y1), Math.max(draft.x0, draft.x1), Math.max(draft.y0, draft.y1)]);
      markDrag.current = null;
      setDraft(null);
      return;
    }
    const d = drag.current;
    if (stage.current) delete stage.current.dataset.panning;
    window.setTimeout(() => { if (drag.current === d) drag.current = null; }, 0);
  };
  const markKey = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (!page) return;
    const at = cursor ?? { x: page.width / 2, y: page.height / 2 };
    const unit = (e.shiftKey ? 10 : 1) * (page.width / 100);
    const dir: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const clamp = (v: number, max: number) => Math.min(max, Math.max(0, v));
    if (dir[e.key]) {
      const next = { x: clamp(at.x + dir[e.key][0] * unit, page.width), y: clamp(at.y + dir[e.key][1] * unit, page.height) };
      setCursor(next);
      if (anchor) setDraft({ x0: anchor.x, y0: anchor.y, x1: next.x, y1: next.y });
      setSaid(`Cursor at ${Math.round((next.x / page.width) * 100)} percent across, ${Math.round((next.y / page.height) * 100)} percent down`);
    } else if (e.key === "Enter" || e.key === " ") {
      if (!anchor) {
        setCursor(at); setAnchor(at); setDraft({ x0: at.x, y0: at.y, x1: at.x, y1: at.y });
        setSaid("Box started here. Move the arrow keys to size it, then press Enter to finish.");
      } else {
        setMarked([Math.min(anchor.x, at.x), Math.min(anchor.y, at.y), Math.max(anchor.x, at.x), Math.max(anchor.y, at.y)]);
        setAnchor(null); setDraft(null); setSaid("");
      }
    } else if (e.key === "Escape") {
      if (anchor) { setAnchor(null); setDraft(null); setSaid("Box cancelled."); } else { setMarking(false); setCursor(null); setSaid("Mark-up off."); }
    } else return;
    e.preventDefault();
    e.stopPropagation();
  };
  const onStageKey = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const el = stage.current;
    if (!el || (e.target as HTMLElement) !== el) return;
    if (marking) return markKey(e);
    const d = 80;
    const move: Record<string, [number, number]> = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, -d], ArrowDown: [0, d] };
    if (move[e.key]) { el.scrollBy({ left: move[e.key][0], top: move[e.key][1] }); e.preventDefault(); }
  };

  const jump = (to: { pageId: string; focus: string | null } | undefined) => { if (to) viewer.open(to.pageId, { focus: to.focus }); };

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
  const seals = sheet ? sealsOf(sheet) : [];
  const selectedLink = selected?.key.startsWith("link:") ? outgoing.find((l) => `link:${l.id}` === selected.key) : undefined;
  const selectedTarget = selectedLink ? linkTarget(selectedLink) : undefined;

  return (
    <div className="viewer__inner">
      {marked && page && <MarkupDialog projectId={data.id} pageId={pageId} box={marked} onClose={() => setMarked(null)} onDone={() => { setMarked(null); data.comments.reload(); }} />}
      <div className="viewer__head">
        <div className="viewer__line">
          <div className="viewer__heading">
            <div className="viewer__title">{page ? title : <Skeleton w={180} h={16} />}</div>
            <div className="helper">{page ? `${fileName} · p. ${page.number}${near.total ? ` of ${near.total}` : ""}` : " "}</div>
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
      </div>

      <div className="viewer__bar">
        <div className="viewer__zoom" role="group" aria-label="Zoom">
          <button className="btn btn--icon" onClick={() => goZoom(zoom / 1.25)} disabled={zoom <= MIN_ZOOM} aria-label="Zoom out (-)" title="Zoom out  -"><ZoomOut size={16} /></button>
          <span className="viewer__zoomval mono" aria-live="polite">{Math.round(zoom * 100)}%</span>
          <button className="btn btn--icon" onClick={() => goZoom(zoom * 1.25)} disabled={zoom >= MAX_ZOOM} aria-label="Zoom in (+)" title="Zoom in  +"><ZoomIn size={16} /></button>
          <button className="btn btn--icon" onClick={() => { goZoom(1); stage.current?.scrollTo({ left: 0, top: 0, behavior: glide() }); }} aria-label="Fit whole sheet (0)" title="Fit whole sheet  0"><ZoomFit size={16} /></button>
          <button className="btn btn--icon" onClick={zoomToItem} disabled={!selected} aria-label="Zoom to the selected box (z)" title="Zoom to the selected box  z"><ZoomArea size={16} /></button>
          {mayMark && <button className="btn btn--icon" aria-pressed={marking} onClick={() => { setMarking((m) => !m); setAnchor(null); setDraft(null); setCursor(null); stage.current?.focus(); }} aria-label="Mark up this sheet" title="Mark up: draw a box or click a spot, then write a comment"><AddComment size={16} /></button>}
          <button className="btn btn--icon" aria-pressed={showKey} onClick={() => setShowKey((s) => !s)} aria-label="Key and shortcuts (?)" title="Key and shortcuts  ?"><Keyboard size={16} /></button>
        </div>
        <div className="viewer__layers" role="group" aria-label="Show on page">
          {present.map(({ layer, label }) => (
            <button key={layer} className="chip" data-layer-key={layer} aria-pressed={layersOn[layer]}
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
              <dt><span className="sw" style={{ borderColor: "var(--red)" }} />Red</dt><dd>needs a decision: missing target, expired seal</dd>
              <dt><span className="sw" style={{ borderColor: "var(--yellow-icon)", borderStyle: "dashed" }} />Dashed amber</dt><dd>unclear: another discipline, unread text, unconfirmed value</dd>
              <dt><span className="sw" style={{ borderColor: "var(--select-line)" }} />Pale blue</dt><dd>a reference that lands on a real target</dd>
              <dt><span className="sw" style={{ borderColor: "var(--green)" }} />Green</dt><dd>a seal that is in date</dd>
              <dt><span className="sw" />Black</dt><dd>what the system read: label, note, view, value</dd>
            </dl>
          </div>
          <div>
            <h2>Keys</h2>
            <dl>
              <dt><kbd>n</kbd> <kbd>p</kbd></dt><dd>next, previous item</dd>
              <dt><kbd>c</kbd></dt><dd>tick this item</dd>
              <dt><kbd>,</kbd> <kbd>.</kbd></dt><dd>previous, next page</dd>
              <dt><kbd>+</kbd> <kbd>-</kbd> <kbd>0</kbd></dt><dd>zoom, fit whole sheet</dd>
              <dt><kbd>z</kbd></dt><dd>zoom to the selected box</dd>
              <dt><kbd>↑</kbd> <kbd>↓</kbd></dt><dd>move in the list (after opening one)</dd>
              <dt><kbd>Esc</kbd></dt><dd>close</dd>
            </dl>
          </div>
        </div>
      )}

      <p className="sr-only" role="status" aria-live="polite">{said}</p>
      <div className="stage" ref={stage} tabIndex={0} role="region" aria-label={marking ? "Page image, mark-up on. Arrow keys move the cursor, Shift moves it faster. Enter starts a box and Enter again finishes it. Escape cancels." : "Page image. Arrow keys scroll."} data-marking={marking}
        onKeyDown={onStageKey}
        onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}>
        {page ? (
          <div className="stage__inner" ref={inner} style={{ width: fitW ? `${fitW * zoom}px` : "100%", aspectRatio: `${aspect}` }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img key={src} src={src} alt={`${fileName} page ${page.number}`} draggable={false}
              className="stage__img" data-loaded={loaded} onLoad={() => setArrived(src)} onError={() => setBroken(src)} />
            {!loaded && !failed && <div className="skeleton stage__skel" aria-hidden />}
            {failed && !loaded && (
              <div className="stage-error" role="alert">
                <strong>The page image did not load.</strong>
                <span className="helper">The list on this page still works. Check that the backend is running.</span>
                <button className="btn btn--tertiary btn--sm" onClick={() => setRetry((n) => n + 1)}>Try again</button>
              </div>
            )}
            {loaded && here.map((c) => {
              const ev = c.evidence.find((x) => x.source === "markup" && x.page_id === pageId)!;
              return <div key={c.id} className="markbox" data-note={c.kind === "note"} style={pct(ev.box as Box, page.width, page.height)} title={c.body} aria-label={`${c.kind === "note" ? "Note" : "Comment"}: ${c.body}`} />;
            })}
            {marking && cursor && <div className="markcross" aria-hidden style={{ left: `${(cursor.x / page.width) * 100}%`, top: `${(cursor.y / page.height) * 100}%` }} />}
            {draft && <div className="markbox markbox--draft" style={pct([Math.min(draft.x0, draft.x1), Math.min(draft.y0, draft.y1), Math.max(draft.x0, draft.x1), Math.max(draft.y0, draft.y1)], page.width, page.height)} />}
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

      {selected && (
        <div className="picked" data-tone={selected.tone} aria-live="polite">
          <div className="picked__text">
            <strong>{short(selected.label, 90)}</strong>
            {selected.sub && <span>{selected.sub}</span>}
          </div>
          {selectedTarget && (
            <button className="btn btn--tertiary btn--sm" onClick={() => jump(selectedTarget)}>Go to target <Launch size={16} aria-hidden /></button>
          )}
          <button className="btn btn--ghost btn--sm" onClick={zoomToItem}>Zoom in <ZoomArea size={16} aria-hidden /></button>
        </div>
      )}

      <div className="onpage" data-open={drawer}>
        <button className="onpage__toggle" aria-expanded={drawer} onClick={() => setDrawer((d) => !d)}>
          <ChevronDown size={16} aria-hidden />
          <span>On this page</span>
          <span className="helper">{overlays.length + incoming.length} {overlays.length + incoming.length === 1 ? "item" : "items"}</span>
        </button>
        {drawer && (
          <div className="onpage__scroll">
            {sheet && (
              <section className="onpage__group">
                <div className="onpage__head">
                  <h2>Sheet</h2>
                  <ConfidenceTag level={sheet.confidence} />
                  <div className="spacer" />
                  <Checkbox label="Mark as checked" checked={checked.has(`sheet:${sheet.id}`)} onChange={() => toggleChecked(`sheet:${sheet.id}`)} />
                </div>
                {sheet.sources.read?.summary && <p className="helper" style={{ marginBottom: 8 }}>{sheet.sources.read.summary}</p>}
                {sheetFlags(sheet.flags).length > 0 && (
                  <ul className="flaglist">
                    {sheetFlags(sheet.flags).map((f, i) => {
                      const d = describeFlag(f);
                      return (
                        <li key={i}><WarningAlt size={16} aria-hidden />
                          <span>{d.text}{d.items && <ul className="flaglist__items">{d.items.map((x, k) => <li key={k}>{x}</li>)}</ul>}</span>
                        </li>
                      );
                    })}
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
                <div className="sealrow">
                  {seals.length === 0
                    ? <span className="helper">{sheet.seal ? "A seal was found on this sheet." : "No seal found on this sheet."}</span>
                    : seals.map((s, i) => {
                      const flagged = sealFlag(pageId, s.box);
                      return (
                        <span key={i} className="sealrow__one">
                          <span>{sealWho(s)}{s.expiry ? `, expires ${fmtSealDate(s.expiry)}` : ""}</span>
                          {flagged && <Tag tone="red">Expired</Tag>}
                        </span>
                      );
                    })}
                </div>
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
                      const target = link ? linkTarget(link) : undefined;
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
                        <button className="ent__main" onClick={() => from && viewer.open(from, { focus: `link:${l.id}` })}>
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
        )}
      </div>
    </div>
  );
}
