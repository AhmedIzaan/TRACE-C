import type { CompareReport, CompareRow, DocumentRow, Fact, LinkRow, Seal, Sheet } from "./api";
import { fmtMonth } from "./format";
import { citeStatus, REF_STATUS, refSentence, refStatus } from "./refs";
import { parseSealDate, sealFocus, sealPerson, sealsOf, sealState, sealWho, sheetDate } from "./seals";
import { COMPARE, factValueShort, topicInfo } from "./topics";

export type FindingKind = "compare" | "reference" | "seal" | "citation";
export const KIND_LABEL: Record<FindingKind, string> = {
  compare: "Drawings vs reports", reference: "References", seal: "Seals", citation: "Report citations",
};

export type FindingTarget = { label: string; pageId: string; focus: string | null };
export type Finding = {
  /** Also the tick id kept in the browser. */
  id: string;
  kind: FindingKind;
  tone: "red" | "yellow";
  status: string;
  sentence: string;
  sub?: string;
  /** "S-101 · p. 31" */
  where: string;
  pageId: string;
  focus: string | null;
  /** Order inside its kind. */
  rank?: number;
  /** Other places to look at, such as the report page that says something different. */
  also: FindingTarget[];
};

export type FindingSources = {
  links?: LinkRow[]; sheets?: Sheet[]; compare?: CompareRow[]; documents?: DocumentRow[];
  sheetByPage: Map<string, Sheet>;
};

const pageOf = (page: number) => `p. ${page}`;

function whereOf(src: FindingSources, pageId: string, file: string, page: number) {
  const sheet = src.sheetByPage.get(pageId);
  return sheet?.number ? `${sheet.number} · ${pageOf(page)}` : `${file} · ${pageOf(page)}`;
}

const sameFact = (f: Fact) => `fact:${f.id}`;

function reportName(r: CompareReport, docs: Map<string, DocumentRow>) {
  const doc = docs.get(r.document);
  return r.date ? `${fmtMonth(r.date)} report` : doc?.firm || doc?.file_name || "a report";
}
const values = (facts: Fact[]) => [...new Set(facts.map((f) => factValueShort(f)))].join(" or ");

function compareFindings(src: FindingSources, docs: Map<string, DocumentRow>): Finding[] {
  // Rows that disagree with the same reports are one issue (a report that moved to a newer code changes
  // every seismic value at once), so they become one finding listing each value.
  const groups = new Map<string, CompareRow[]>();
  for (const row of src.compare ?? []) {
    if (!COMPARE[row.status]?.todo || !row.drawing.length) continue;
    const other = row.reports.filter((r) => r.facts.length && !r.same).map((r) => r.document).sort();
    const key = `${row.status}|${other.join(",")}`;
    groups.set(key, [...(groups.get(key) ?? []), row]);
  }
  const out: Finding[] = [];
  for (const rows of groups.values()) {
    const row = rows[0];
    const meta = COMPARE[row.status];
    const reports = row.reports.filter((r) => r.facts.length);
    const agree = reports.filter((r) => r.same);
    const other = reports.filter((r) => !r.same);
    const names = (rs: CompareReport[], join: string) => rs.map((r) => reportName(r, docs)).join(join);
    const label = (r: CompareRow) => topicInfo(r.topic).label;
    const otherVals = (r: CompareRow) => values(r.reports.filter((x) => x.facts.length && !x.same).flatMap((x) => x.facts));
    let sentence: string;
    if (rows.length > 1) {
      const list = rows.map((r) => `${label(r)} ${values(r.drawing)} (${otherVals(r)})`).join("; ");
      sentence = row.status === "matches_older"
        ? `${rows.length} values on the drawings match the ${names(agree, " and ")} but not the ${names(other, " or ")}. Drawings (${names(other, " / ")}): ${list}.`
        : `${rows.length} values on the drawings differ from the ${names(other, " and ")}. Drawings (reports): ${list}.`;
    } else if (row.status === "matches_older") {
      sentence = `${label(row)}: the drawings say ${values(row.drawing)}, which matches the ${names(agree, " and ")} but not the ${names(other, " or ")} (${otherVals(row)}).`;
    } else {
      sentence = `${label(row)}: the drawings say ${values(row.drawing)}; ${reports.map((r) => `the ${reportName(r, docs)} says ${values(r.facts)}`).join(", ")}.`;
    }
    const drawing = row.drawing[0];
    out.push({
      id: `cmp:${rows.map((r) => r.topic).join("+")}`, kind: "compare", tone: row.status === "differs" ? "red" : "yellow",
      status: meta.label, sentence, sub: meta.hint,
      where: whereOf(src, drawing.page_id, drawing.file_name, drawing.page),
      pageId: drawing.page_id, focus: sameFact(drawing),
      also: (other.length ? other : reports).slice(-2).map((r) => ({
        label: `${reportName(r, docs)}, ${pageOf(r.facts[0].page)}`, pageId: r.facts[0].page_id, focus: r.facts[0].box ? sameFact(r.facts[0]) : null,
      })),
    });
  }
  return out;
}

/** What a reference finding is about: callouts with the same cause are one finding (every "see architectural
 * drawings" in a set with no architectural sheets, every callout to the same missing sheet or detail). */
function refCause(l: LinkRow, status: string) {
  const key = (x: string | null | undefined) => (x ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  switch (status) {
    case "discipline_missing": return `${status}|${key(l.info.discipline) || "other"}`;
    case "detail_missing": return `${status}|${l.to_page ?? key(l.target)}|${key(l.detail)}`;
    case "number_typo": return `${status}|${key(l.target)}|${l.to_page}`;
    default: return `${status}|${key(l.target)}`;
  }
}

function referenceFindings(src: FindingSources): Finding[] {
  const groups = new Map<string, LinkRow[]>();
  for (const l of src.links ?? []) {
    if (l.kind !== "reference") continue;
    const status = refStatus(l);
    if (!REF_STATUS[status].todo) continue;
    const k = refCause(l, status);
    groups.set(k, [...(groups.get(k) ?? []), l]);
  }
  const out: Finding[] = [];
  for (const [k, refs] of groups) {
    const l = refs[0];
    const meta = REF_STATUS[refStatus(l)];
    const { text, sub } = refSentence(l, (pg) => {   // a mistyped number: name the sheet it most likely means, "L-2.50 (p. 6)"
      const sheet = (src.sheets ?? []).find((x) => x.page === pg && x.file_name === l.file_name);
      return sheet?.number && refStatus(l) === "number_typo" ? `${sheet.number} (p. ${pg})` : `p. ${pg}`;
    });
    const n = refs.length;
    const sentence = n === 1
      ? `“${l.text}” ${text.charAt(0).toLowerCase()}${text.slice(1)}`
      : `${n} ${refStatus(l) === "discipline_missing" ? "notes" : "callouts"} ${text.replace(/^Points/, "point")}`;
    const quotes = [...new Set(refs.map((r) => r.text))];
    const shownQuotes = quotes.slice(0, 3).map((q) => `“${q.length > 70 ? `${q.slice(0, 70).trimEnd()}…` : q}”`).join("; ");
    out.push({
      id: n === 1 ? `link:${l.id}` : `refs:${k}`, kind: "reference", tone: meta.tone === "red" ? "red" : "yellow",
      status: meta.label, rank: meta.rank * 1000 - n, sentence,
      sub: n === 1 ? sub : [sub, `${shownQuotes}${quotes.length > 3 ? ` and ${quotes.length - 3} more` : ""}.`].filter(Boolean).join(" "),
      where: whereOf(src, l.page_id, l.file_name, l.page), pageId: l.page_id, focus: l.box ? `link:${l.id}` : null,
      also: refs.slice(1).map((r) => ({
        label: whereOf(src, r.page_id, r.file_name, r.page), pageId: r.page_id, focus: r.box ? `link:${r.id}` : null,
      })),
    });
  }
  // in REF_STATUS order, larger groups first
  return out.sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
}

const sealDay = (d: Date) => d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
const mostCommon = (xs: string[]) => [...xs.reduce((m, x) => m.set(x, (m.get(x) ?? 0) + 1), new Map<string, number>())]
  .sort((a, b) => b[1] - a[1])[0]?.[0];

function sealFindings(src: FindingSources): Finding[] {
  const sheets = src.sheets ?? [];
  const out: Finding[] = [];
  const at = (s: Sheet, i: number | null): FindingTarget => ({
    label: `${s.number ?? s.file_name}, ${pageOf(s.page)}`, pageId: s.page_id, focus: i === null ? null : sealFocus(s, i),
  });
  const place = (s: Sheet) => s.number ?? pageOf(s.page);

  // Expired seals, one finding per person and expiry date: judged against the sheet's own date when it has one.
  type Hit = { sheet: Sheet; i: number; seal: Seal; before: boolean };
  const expired = new Map<string, Hit[]>();
  for (const s of sheets) {
    const signed = sheetDate(s);
    sealsOf(s).forEach((seal, i) => {
      if (sealState(seal) !== "expired") return;
      const end = parseSealDate(seal.expiry)!;
      const key = `${sealPerson(seal)}|${end.toDateString()}`;
      expired.set(key, [...(expired.get(key) ?? []), { sheet: s, i, seal, before: !!signed && end < signed }]);
    });
  }
  for (const [key, hits] of expired) {
    const before = hits.filter((h) => h.before);
    const first = (before.length ? before : hits)[0];
    const who = sealWho({ ...first.seal, name: mostCommon(hits.map((h) => h.seal.name ?? "")) || null,
      license_number: mostCommon(hits.map((h) => h.seal.license_number ?? "")) || null });
    const on = hits.map((h) => place(h.sheet));
    const day = sealDay(parseSealDate(first.seal.expiry)!);
    out.push({
      id: `seal:${key}`, kind: "seal", tone: before.length ? "red" : "yellow",
      status: before.length ? "Expired when signed" : "Seal has lapsed",
      sentence: before.length
        ? `${who}: the seal expired ${day}, before the date on ${before.map((h) => place(h.sheet)).join(", ")}.`
        : `${who}: the seal shows expiry ${day} on ${on.length === 1 ? `sheet ${on[0]}` : `${on.length} sheets (${on.join(", ")})`}. The sheets are dated before that, so it was current when signed; it has lapsed since.`,
      sub: "Check the renewal date in the seal, and whether the set needs a current seal.",
      where: whereOf(src, first.sheet.page_id, first.sheet.file_name, first.sheet.page), pageId: first.sheet.page_id,
      focus: sealFocus(first.sheet, first.i), also: hits.filter((h) => h !== first).map((h) => at(h.sheet, h.i)),
    });
  }

  // A sheet with no seal, in a set whose other sheets are sealed.
  if (sheets.some((s) => sealsOf(s).length)) {
    for (const s of sheets) {
      if (sealsOf(s).length || s.seal !== false && s.sources.read?.title_block?.seal !== false) continue;
      out.push({
        id: `noseal:${s.id}`, kind: "seal", tone: "yellow", status: "No seal found",
        sentence: `No engineer's or architect's seal was found on ${s.number ? `sheet ${s.number}` : pageOf(s.page)}.`,
        sub: "Other sheets in the set are sealed. Check the title block by eye.",
        where: whereOf(src, s.page_id, s.file_name, s.page), pageId: s.page_id, focus: null, also: [],
      });
    }
  }

  // One person's seal read differently on different sheets: the name or licence is unsure, so say so.
  const people = new Map<string, Hit[]>();
  for (const s of sheets) sealsOf(s).forEach((seal, i) => {
    const k = sealPerson(seal);
    if (k) people.set(k, [...(people.get(k) ?? []), { sheet: s, i, seal, before: false }]);
  });
  for (const [k, hits] of people) {
    const reading = (h: Hit) => [h.seal.name, h.seal.license_number].filter(Boolean).join(", ").toUpperCase().replace(/\s+/g, " ");
    const variants = [...new Set(hits.map(reading))];
    if (variants.length < 2) continue;
    const list = variants.map((v) => `${v} (${hits.filter((h) => reading(h) === v).map((h) => place(h.sheet)).join(", ")})`).join("; ");
    out.push({
      id: `sealread:${k}`, kind: "seal", tone: "yellow", status: "Seal read differs",
      sentence: `The seal is read differently on different sheets: ${list}.`,
      sub: "Either the stamps differ or the reading is unsure. Compare the seals by eye.",
      where: whereOf(src, hits[0].sheet.page_id, hits[0].sheet.file_name, hits[0].sheet.page), pageId: hits[0].sheet.page_id,
      focus: sealFocus(hits[0].sheet, hits[0].i), also: hits.slice(1).map((h) => at(h.sheet, h.i)),
    });
  }
  return out;
}

function citationFindings(src: FindingSources, docs: Map<string, DocumentRow>): Finding[] {
  const out: Finding[] = [];
  for (const l of src.links ?? []) {
    if (l.kind !== "cites") continue;
    const meta = citeStatus(l, l.to_document_id ? docs.get(l.to_document_id) : undefined);
    if (!meta.todo) continue;
    out.push({
      id: `link:${l.id}`, kind: "citation", tone: "yellow", status: meta.label, sentence: meta.text,
      sub: l.text.length > 160 ? `${l.text.slice(0, 160).trimEnd()}…` : l.text,
      where: whereOf(src, l.page_id, l.file_name, l.page), pageId: l.page_id, focus: l.box ? `link:${l.id}` : null, also: [],
    });
  }
  return out;
}

/** Everything the system could not confirm, in the order a reviewer should meet it. */
export function buildFindings(src: FindingSources): Finding[] {
  const docs = new Map((src.documents ?? []).map((d) => [d.id, d]));
  return [...compareFindings(src, docs), ...referenceFindings(src), ...sealFindings(src), ...citationFindings(src, docs)];
}
