import type { Box, DocumentRow, Evidence, Fact, FindingDecision, FindingRow, LinkRow, PageRow, Region, Sheet } from "./api";
import { fmtMonth } from "./format";
import { sealsOf } from "./seals";

// Findings are made by the agents and stored (docs/AGENTS.md). Nothing here decides whether something is a finding,
// how bad it is or what it says: that is `severity`, `kind`, `sentence` and `info` from the API. This file only
// turns a stored finding into a row for the list: a tone, a place label, and where to open it in the viewer.

/** Display names for the source filter, and the order sources are listed in. Unknown agents come last under their id. */
const AGENT_LABEL: Record<string, string> = {
  drawings_vs_reports: "Drawings vs reports", references: "References", seals: "Seals", report_citations: "Report citations",
  completeness: "Completeness", sheet_index: "Sheet index",
};
const AGENT_ORDER = Object.keys(AGENT_LABEL);
const words = (text: string) => { const w = text.replace(/[_.]/g, " "); return w.charAt(0).toUpperCase() + w.slice(1); };
export const agentLabel = (agent: string) => AGENT_LABEL[agent] ?? words(agent);
const agentRank = (agent: string) => { const i = AGENT_ORDER.indexOf(agent); return i < 0 ? AGENT_ORDER.length : i; };

export type FindingTarget = { label: string; pageId: string; focus: string | null };
export type Finding = {
  /** The fingerprint: stable across runs, so it is also the tick id kept in the browser. */
  id: string;
  agent: string;
  agentLabel: string;
  kind: string;
  severity: FindingRow["severity"];
  tone: "red" | "yellow" | "gray";
  /** Short label for the tag: the agent's own text, or the kind made readable. */
  status: string;
  sentence: string;
  sub?: string;
  /** "S-101 · p. 31"; empty when the evidence has no place. */
  where: string;
  /** The page to open, or null when the evidence has no page (a missing document points at the application form). */
  pageId: string | null;
  focus: string | null;
  /** Other places to look at (the other evidence items that have a page). */
  also: FindingTarget[];
  evidence: Evidence[];
  info: FindingRow["info"];
  /** The stored row's id (changes when the agent runs again; `id` does not): what a decision is posted to. */
  rowId: string;
  /** What a person decided (the newest decision), or null. */
  decision: FindingDecision | null;
  /** A person has confirmed, edited or dismissed it. */
  decided: boolean;
};

export const sameBox = (a: Box | null | undefined, b: Box | null | undefined) =>
  !!a && !!b && a.length === b.length && a.every((v, i) => Math.abs(v - b[i]) < 0.05);

export type FindingSources = {
  links?: LinkRow[]; facts?: Fact[]; sheets?: Sheet[]; regions?: Region[]; documents?: DocumentRow[];
  pageById: Map<string, PageRow>; fileNameOf: (page: PageRow) => string; sheetByPage: Map<string, Sheet>;
};

/** The key the viewer gives the box a finding points at, so the page opens with that box selected. */
export function focusFor(ev: Evidence, src: Pick<FindingSources, "links" | "facts" | "sheets" | "regions">): string | null {
  if (!ev.page_id || !ev.box) return null;
  const at = (page_id: string) => page_id === ev.page_id;
  const link = src.links?.find((l) => at(l.page_id) && l.text === ev.quote && sameBox(l.box, ev.box));
  if (link) return `link:${link.id}`;
  const fact = src.facts?.find((f) => at(f.page_id) && f.quote === ev.quote && sameBox(f.box, ev.box));
  if (fact) return `fact:${fact.id}`;
  const sheet = src.sheets?.find((s) => at(s.page_id));
  if (sheet) {
    const seals = sealsOf(sheet);
    const i = seals.findIndex((s) => sameBox(s.box, ev.box));
    if (i >= 0) return `seal:${sheet.page_id}:${i}`;
    if (!seals.some((s) => s.box) && sameBox(sheet.seal_box, ev.box)) return `seal:${sheet.page_id}`;
    if (sameBox(sheet.number_box, ev.box)) return `number:${sheet.id}`;
    if (sameBox(sheet.title_box, ev.box)) return `title:${sheet.id}`;
  }
  const region = src.regions?.find((r) => at(r.page_id) && (r.kind === "view" || r.kind === "table" || r.kind === "notes") && sameBox(r.box, ev.box));
  return region ? `view:${region.id}` : null;
}

/** Stored findings in the order a reviewer should meet them: by source, then issues before possible problems, then larger groups. */
export function buildFindings(rows: FindingRow[], src: FindingSources): Finding[] {
  const severity = { issue: 0, possible: 1, info: 2 } as const;
  const place = (ev: Evidence) => {
    const page = ev.page_id ? src.pageById.get(ev.page_id) : undefined;
    if (!ev.page_id || !page) return "";
    const sheet = src.sheetByPage.get(ev.page_id);
    return `${sheet?.number ?? src.fileNameOf(page)} · p. ${page.number}`;
  };
  const docs = new Map((src.documents ?? []).map((d) => [d.id, d]));
  const label = (ev: Evidence) => {
    const doc = ev.document_id ? docs.get(ev.document_id) : undefined;
    const page = ev.page_id ? src.pageById.get(ev.page_id) : undefined;
    return ev.role === "report" && doc?.date ? `${fmtMonth(doc.date)} report, p. ${page?.number ?? "?"}` : place(ev);
  };

  const out = rows.map((f): Finding => {
    const paged = f.evidence.filter((e) => e.page_id);
    const first = paged[0];
    const form = f.evidence.some((e) => e.source === "form");
    return {
      id: f.fingerprint, agent: f.agent, agentLabel: f.agent_label ?? agentLabel(f.agent), kind: f.kind, severity: f.severity,
      tone: f.severity === "issue" ? "red" : f.severity === "possible" ? "yellow" : "gray",
      status: f.info.label ?? f.info.status ?? words(f.kind.split(".").pop() ?? f.kind),
      sentence: f.sentence, sub: f.info.sub ?? f.info.hint ?? f.info.note,
      where: f.info.where ?? (first ? place(first) : form ? "Application form" : ""),
      pageId: first?.page_id ?? null,
      focus: first ? focusFor(first, src) : null,
      also: paged.slice(1).map((e) => ({ label: label(e), pageId: e.page_id!, focus: focusFor(e, src) })),
      evidence: f.evidence, info: f.info,
      rowId: f.id, decision: f.decision ?? null, decided: !!f.decision && f.decision.decision !== "reopened",
    };
  });
  const size = (f: Finding) => (typeof f.info.count === "number" ? f.info.count : 1);
  return out.map((f, i) => ({ f, i })).sort((a, b) =>
    agentRank(a.f.agent) - agentRank(b.f.agent) || severity[a.f.severity] - severity[b.f.severity] || size(b.f) - size(a.f) || a.i - b.i,
  ).map((x) => x.f);
}

/** Seal findings that say a seal has expired (the seals agent's `expired_when_signed` and `lapsed`); they carry the seal's box as evidence. */
const isSealExpiry = (f: Finding) => f.kind === "seal.expired_when_signed" || f.kind === "seal.lapsed";

/** The worst seal-expiry finding on a page, or on the seal with this box. */
export const sealExpiryAt = (findings: Finding[], pageId: string, box?: Box | null) => findings
  .filter((f) => isSealExpiry(f) && f.evidence.some((e) => e.page_id === pageId && (!box || sameBox(e.box, box))))
  .sort((a, b) => a.severity.localeCompare(b.severity))[0];   // "issue" sorts before "possible"

/** The fact topics the drawings-vs-reports findings list. */
export const comparedTopics = (findings: Finding[]) => new Set(findings.filter((f) => f.agent === "drawings_vs_reports")
  .flatMap((f) => (Array.isArray(f.info.rows) ? (f.info.rows as { topic: string }[]) : []).map((r) => r.topic)));

/** The finding (from the named agent) that has this box and quote on this page as evidence, if any. `also` narrows it
 * further (two callouts can share a box and text but differ in what they point at). */
export function findingAt(findings: Finding[], agent: string, pageId: string, box: Box | null, quote: string, also: (f: Finding) => boolean = () => true) {
  return box ? findings.find((f) => f.agent === agent && also(f)
    && f.evidence.some((e) => e.page_id === pageId && e.quote === quote && sameBox(e.box, box))) : undefined;
}
