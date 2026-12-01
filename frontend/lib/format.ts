export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

export const fmtBytes = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`);

export function fmtDate(value: string | null | undefined) {
  if (!value) return "";
  const day = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);                // a calendar date (a due date) has no time zone: do not shift it
  const d = day ? new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3])) : new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

/** "Jul 2020" */
export function fmtMonth(value: string | null | undefined) {
  if (!value) return "";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString(undefined, { year: "numeric", month: "short" });
}

export function fmtDateTime(value: string | null | undefined) {
  if (!value) return "";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

const KIND: Record<string, string> = { drawing_set: "Drawing set", report: "Report", calcs: "Calculations" };
export const kindLabel = (kind: string) => KIND[kind] ?? kind.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

const SOURCE: Record<string, string> = {
  index: "Sheet index", bookmark: "Bookmark", title_block: "Title block", read: "Read from the sheet", vision: "Read from the sheet", ocr: "OCR",
};
export const sourceLabel = (key: string) => SOURCE[key] ?? key.replace(/_/g, " ");

export const pageRange = (first: number, last: number) => (first === last ? `p. ${first}` : `pp. ${first}–${last}`);

/** Matched words come back from the search API wrapped in [[ ]]. */
export const splitHits = (text: string) => text.split(/(\[\[.*?\]\])/g).filter(Boolean).map((part) =>
  part.startsWith("[[") ? { hit: true, text: part.slice(2, -2) } : { hit: false, text: part });

const QUEUE: Record<string, string> = { geotech: "Geotechnical", lead: "Review lead" };
/** A queue's id in words. */
export const queueName = (id: string) => QUEUE[id] ?? id.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
