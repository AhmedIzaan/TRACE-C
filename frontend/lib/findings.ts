import type { CompareReport, CompareRow, DocumentRow, Fact, LinkRow, Sheet } from "./api";
import { fmtMonth } from "./format";
import { citeStatus, REF_STATUS, refSentence, refStatus } from "./refs";
import { fmtSealDate, sealFocus, sealsOf, sealState, sealWho } from "./seals";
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
  const out: Finding[] = [];
  for (const row of src.compare ?? []) {
    const meta = COMPARE[row.status];
    if (!meta?.todo || !row.drawing.length) continue;
    const label = topicInfo(row.topic).label;
    const reports = row.reports.filter((r) => r.facts.length);
    const drawing = row.drawing[0];
    const agree = reports.filter((r) => r.same);
    const other = reports.filter((r) => !r.same);
    let sentence: string;
    if (row.status === "matches_older") {
      sentence = `${label}: the drawings say ${values(row.drawing)}, which matches the ${agree.map((r) => reportName(r, docs)).join(" and ")} but not the ${other.map((r) => reportName(r, docs)).join(" or ")} (${values(other.flatMap((r) => r.facts))}).`;
    } else {
      sentence = `${label}: the drawings say ${values(row.drawing)}; ${reports.map((r) => `the ${reportName(r, docs)} says ${values(r.facts)}`).join(", ")}.`;
    }
    out.push({
      id: `cmp:${row.topic}`, kind: "compare", tone: row.status === "differs" ? "red" : "yellow", status: meta.label,
      sentence, sub: meta.hint,
      where: whereOf(src, drawing.page_id, drawing.file_name, drawing.page),
      pageId: drawing.page_id, focus: sameFact(drawing),
      also: (other.length ? other : reports).slice(-2).map((r) => ({
        label: `${reportName(r, docs)}, ${pageOf(r.facts[0].page)}`, pageId: r.facts[0].page_id, focus: r.facts[0].box ? sameFact(r.facts[0]) : null,
      })),
    });
  }
  return out;
}

function referenceFindings(src: FindingSources): Finding[] {
  const out: Finding[] = [];
  for (const l of src.links ?? []) {
    if (l.kind !== "reference") continue;
    const status = refStatus(l);
    const meta = REF_STATUS[status];
    if (!meta.todo) continue;
    const { text, sub } = refSentence(l, (n) => `p. ${n}`);
    out.push({
      id: `link:${l.id}`, kind: "reference", tone: status === "discipline" ? "yellow" : "red", status: meta.label,
      sentence: `“${l.text}” ${text.charAt(0).toLowerCase()}${text.slice(1)}`, sub,
      where: whereOf(src, l.page_id, l.file_name, l.page), pageId: l.page_id, focus: l.box ? `link:${l.id}` : null, also: [],
    });
  }
  // not_in_set first, then detail_missing, then discipline; sheet order inside each
  return out.sort((a, b) => rank(a) - rank(b));
}
const rank = (f: Finding) => ["Sheet missing", "Detail not found", "Other discipline"].indexOf(f.status);

function sealFindings(src: FindingSources): Finding[] {
  const out: Finding[] = [];
  for (const s of src.sheets ?? []) {
    sealsOf(s).forEach((seal, i) => {
      if (sealState(seal) !== "expired") return;
      out.push({
        id: `seal:${s.id}:${i}`, kind: "seal", tone: "red", status: "Seal expired",
        sentence: `${sealWho(seal)} expired ${fmtSealDate(seal.expiry)}${s.number ? ` on sheet ${s.number}` : ""}.`,
        sub: "Check the renewal date printed in the seal, and whether the sheet needs a current seal.",
        where: whereOf(src, s.page_id, s.file_name, s.page), pageId: s.page_id,
        focus: sealFocus(s, i), also: [],
      });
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
