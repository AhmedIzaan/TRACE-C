import type { Seal, Sheet } from "./api";

/** Seal dates are read off the drawing as printed ("5/31/2027", "3-31-21", "03/31/2026"). */
export function parseSealDate(text: string | null | undefined): Date | null {
  if (!text) return null;
  const s = text.trim();
  let m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  m = s.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$/);
  if (m) {
    const year = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3]);
    return new Date(year, Number(m[1]) - 1, Number(m[2]));
  }
  const t = Date.parse(s);
  return Number.isNaN(t) ? null : new Date(t);
}

export type SealState = "expired" | "valid" | "unknown";

export function sealState(seal: Seal, today = new Date()): SealState {
  const date = parseSealDate(seal.expiry);
  if (!date) return "unknown";
  const end = new Date(date.getFullYear(), date.getMonth(), date.getDate(), 23, 59, 59);
  return end < today ? "expired" : "valid";
}

export const sealsOf = (sheet: Sheet): Seal[] => sheet.sources.read?.seals ?? [];

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

/** The date printed in the title block ("JUNE 1 2026", "04/27/23", "DECEMBER 2019"), or null. */
export function sheetDate(sheet: Sheet): Date | null {
  const raw = sheet.sources.read?.title_block?.date;
  if (typeof raw !== "string" || !raw.trim()) return null;
  const m = raw.toUpperCase().match(/\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.?\s+(?:(\d{1,2}),?\s+)?(\d{4})\b/);
  if (m) return new Date(Number(m[3]), MONTHS.indexOf(m[1]), m[2] ? Number(m[2]) : 1);
  return parseSealDate(raw);
}

/** Worst seal on a sheet: expired before the sheet's date, expired since (today), or fine. */
export function sheetSealState(sheet: Sheet, today = new Date()): "expired_when_signed" | "lapsed" | "ok" {
  const signed = sheetDate(sheet);
  let worst: "expired_when_signed" | "lapsed" | "ok" = "ok";
  for (const seal of sealsOf(sheet)) {
    if (sealState(seal, today) !== "expired") continue;
    if (signed && parseSealDate(seal.expiry)! < signed) return "expired_when_signed";
    worst = "lapsed";
  }
  return worst;
}

/** Seals of one person share a surname; the readings of the rest of the stamp may differ between sheets. */
export const sealPerson = (seal: Seal) => (seal.name ?? "").toUpperCase().replace(/[^A-Z ]/g, " ").trim().split(/\s+/).pop() ?? "";

export function fmtSealDate(text: string | null | undefined) {
  const d = parseSealDate(text);
  return d ? d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : text ?? "";
}

/** "Lynne Dwyer, licence 3607" */
export const sealWho = (seal: Seal) =>
  [seal.name ? seal.name.toLowerCase().replace(/(^|[\s.])([a-z])/g, (_, a: string, b: string) => a + b.toUpperCase()) : "A seal", seal.license_number && `licence ${seal.license_number}`]
    .filter(Boolean).join(", ");

/** The key the viewer gives a seal's box, so a list can open the page with that seal selected. */
export const sealFocus = (sheet: Sheet, i = 0) =>
  sealsOf(sheet)[i]?.box ? `seal:${sheet.page_id}:${i}` : sheet.seal_box ? `seal:${sheet.page_id}` : null;
