"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef } from "react";
import {
  api, Box, CommentRow, CompareRow, DocumentRow, Fact, Job, LinkRow, PageRow, ProjectDetail, Region, Section, Sheet, Statement, StepKey, STEP_KEYS,
} from "./api";
import { buildFindings, comparedTopics, Finding, findingAt, sealExpiryAt } from "./findings";
import { sheetFlags } from "./flags";
import { useChecked } from "./checked";
import { useLive } from "./live";
import { invalidate, Resource, useApi } from "./useApi";

export const STEP_LABEL: Record<StepKey, string> = {
  pages: "Pages, text and OCR",
  documents: "Documents and parts",
  sheets: "Sheets, references and notes",
  reports: "Report sections and citations",
  facts: "Design values (facts)",
  agents: "Checks (agents)",
};

export type StepState = {
  key: StepKey; label: string; status: "idle" | "queued" | "running" | "done" | "failed";
  summary?: Record<string, number | boolean | string>; at?: string | null; error?: string | null; progress?: number;
};

export type SectionRow = Section & { document_id: string };

/** A note the page text does not contain: it came from the image alone, so check it against the sheet. */
export const noteNeedsCheck = (n: Statement) => n.info.grounded === false;
export const factNeedsCheck = (f: Fact) => !f.ok;

/** Where each step stands, from the newest job that touched it. */
function stepStates(jobs: Job[]): StepState[] {
  const runs = jobs.filter((j) => j.kind === "extraction").sort((a, b) => b.created_at.localeCompare(a.created_at));
  return STEP_KEYS.map((key) => {
    const base = { key, label: STEP_LABEL[key] };
    for (const job of runs) {
      const asked = job.steps.length ? STEP_KEYS.filter((k) => job.steps.includes(k)) : STEP_KEYS;
      if (!asked.includes(key)) continue;
      const done = job.summary[key];
      if (job.status === "queued" || job.status === "running") {
        if (done) return { ...base, status: "done" as const, summary: done, at: job.finished_at ?? job.created_at };
        const current = asked.find((k) => !job.summary[k]);
        return current === key && job.status === "running"
          ? { ...base, status: "running" as const, progress: job.progress, at: job.created_at }
          : { ...base, status: "queued" as const, at: job.created_at };
      }
      if (done) return { ...base, status: "done" as const, summary: done, at: job.finished_at ?? job.created_at };
      if (job.status === "failed" && asked.find((k) => !job.summary[k]) === key) {
        return { ...base, status: "failed" as const, error: job.error, at: job.finished_at ?? job.created_at };
      }
    }
    return { ...base, status: "idle" as const };
  });
}

type ProjectData = {
  id: string;
  project: Resource<ProjectDetail>;
  documents: Resource<DocumentRow[]>;
  sheets: Resource<Sheet[]>;
  links: Resource<LinkRow[]>;
  notes: Resource<Statement[]>;
  regions: Resource<Region[]>;
  facts: Resource<Fact[]>;
  compare: Resource<CompareRow[]>;
  /** Stored findings (the agents' output), shaped for the list. `findingsApi` is the request: loading, error, reload. */
  findings: Finding[];
  findingsApi: Resource<unknown>;
  /** Comments and internal notes (T6.3); empty when the person may not read them. */
  comments: Resource<CommentRow[]>;
  pages: Resource<PageRow[]>;
  sections: Resource<SectionRow[]>;
  steps: StepState[];
  busy: boolean;
  checked: Set<string>;
  toggleChecked: (id: string) => void;
  refresh: () => void;
  // lookups
  pageById: Map<string, PageRow>;
  pageIdAt: (fileName: string, page: number) => string | undefined;
  fileNameOf: (page: PageRow) => string;
  sheetByPage: Map<string, Sheet>;
  documentById: Map<string, DocumentRow>;
  neighbours: (pageId: string) => { prev?: string; next?: string; index: number; total: number };
  /** The sheet needs a look: low confidence, flagged, or a seal finding on its page. */
  needsCheck: (sheet: Sheet) => boolean;
  /** The worst seal-expiry finding on a page (or on the seal with this box), if any. */
  sealFlag: (pageId: string, box?: Box | null) => Finding | undefined;
  /** The finding a callout (reference) or report citation is part of, if it is one. */
  linkFinding: (link: LinkRow) => Finding | undefined;
  /** True when a drawings-vs-reports finding lists this topic. */
  isCompareTodo: (topic: string) => boolean;
  /** Where a link leads: the page, and the labelled view on it when the callout names a detail. */
  linkTarget: (link: LinkRow) => { pageId: string; focus: string | null } | undefined;
};

const Ctx = createContext<ProjectData | null>(null);

export function useProjectData() {
  const value = useContext(Ctx);
  if (!value) throw new Error("useProjectData needs a ProjectDataProvider");
  return value;
}

export function ProjectDataProvider({ id, children }: { id: string; children: React.ReactNode }) {
  const project = useApi(`p:${id}:project`, () => api.project(id));
  const documents = useApi(`p:${id}:documents`, () => api.documents(id));
  const sheets = useApi(`p:${id}:sheets`, () => api.sheets(id));
  const links = useApi(`p:${id}:links`, () => api.links(id));
  const notes = useApi(`p:${id}:notes`, () => api.notes(id));
  const regions = useApi(`p:${id}:regions`, () => api.regions(id));
  const facts = useApi(`p:${id}:facts`, () => api.facts(id));
  const compare = useApi(`p:${id}:compare`, () => api.compare(id));
  const pages = useApi(`p:${id}:pages`, () => api.pages(id));
  const findingRows = useApi(`p:${id}:findings`, () => api.findings(id));
  const comments = useApi<CommentRow[]>(`p:${id}:comments`, () => api.comments(id).catch(() => []));

  const reportIds = (documents.data ?? []).filter((d) => d.kind !== "drawing_set").map((d) => d.id);
  const sections = useApi<SectionRow[]>(
    documents.data ? `p:${id}:sections:${reportIds.join(",")}` : null,
    async () => (await Promise.all(reportIds.map(async (docId) =>
      (await api.sections(docId)).map((s) => ({ ...s, document_id: docId }))))).flat(),
  );

  const { checked, toggle } = useChecked(id);

  const jobs = project.data?.jobs ?? [];
  const busy = !!project.data && (project.data.intake.status === "checking" ||
    jobs.some((j) => j.status === "queued" || j.status === "running"));

  // While a job runs, the server tells us when something changes (server-sent events; it falls back to polling if the stream cannot open);
  // when it finishes, refresh everything it may have changed.
  const wasBusy = useRef(false);
  const reloadProject = project.reload;
  useLive(busy ? api.progressUrl(id) : null, { onEvent: () => { reloadProject(); }, onEnd: () => { reloadProject(); }, onTick: () => { reloadProject(); } });
  useEffect(() => {
    if (wasBusy.current && !busy) invalidate(`p:${id}:`);
    wasBusy.current = busy;
  }, [busy, id]);

  const index = useMemo(() => {
    const pageById = new Map((pages.data ?? []).map((p) => [p.id, p]));
    const fileName = new Map((project.data?.files ?? []).map((f) => [f.id, f.name]));
    const byFile = new Map<string, PageRow[]>();
    const idAt = new Map<string, string>();
    for (const p of pages.data ?? []) {
      const name = fileName.get(p.file_id) ?? "";
      idAt.set(`${name}|${p.number}`, p.id);
      byFile.set(p.file_id, [...(byFile.get(p.file_id) ?? []), p]);
    }
    for (const list of byFile.values()) list.sort((a, b) => a.number - b.number);
    const pageIdAt = (name: string, page: number) => idAt.get(`${name}|${page}`);
    const docs = new Map((documents.data ?? []).map((d) => [d.id, d]));
    const squash = (t: string | null | undefined) => (t ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");
    const viewsByPage = new Map<string, Region[]>();
    for (const r of regions.data ?? []) if (r.kind === "view") viewsByPage.set(r.page_id, [...(viewsByPage.get(r.page_id) ?? []), r]);
    const linkTarget = (l: LinkRow) => {
      if (l.kind === "reference") {
        const pageId = l.to_page ? pageIdAt(l.to_file ?? l.file_name, l.to_page) : undefined;
        if (!pageId) return undefined;
        const view = l.detail ? (viewsByPage.get(pageId) ?? []).find((v) => squash(v.label) === squash(l.detail)) : undefined;
        return { pageId, focus: view ? `view:${view.id}` : null };
      }
      const doc = l.to_document_id ? docs.get(l.to_document_id) : undefined;
      const pageId = doc ? pageIdAt(doc.file_name, doc.first_page) : undefined;
      return pageId ? { pageId, focus: null } : undefined;
    };
    return {
      pageById,
      linkTarget,
      pageIdAt,
      fileNameOf: (p: PageRow) => fileName.get(p.file_id) ?? "",
      sheetByPage: new Map((sheets.data ?? []).map((s) => [s.page_id, s])),
      documentById: new Map((documents.data ?? []).map((d) => [d.id, d])),
      neighbours: (pageId: string) => {
        const page = pageById.get(pageId);
        const list = page ? byFile.get(page.file_id) ?? [] : [];
        const at = list.findIndex((p) => p.id === pageId);
        return { prev: list[at - 1]?.id, next: list[at + 1]?.id, index: at, total: list.length };
      },
    };
  }, [pages.data, project.data?.files, sheets.data, documents.data, regions.data]);

  const findings = useMemo(
    () => buildFindings(findingRows.data ?? [], {
      links: links.data, facts: facts.data, sheets: sheets.data, regions: regions.data, documents: documents.data,
      pageById: index.pageById, fileNameOf: index.fileNameOf, sheetByPage: index.sheetByPage,
    }),
    [findingRows.data, links.data, facts.data, sheets.data, regions.data, documents.data, index],
  );
  // A finding's tick is a person's decision, stored with who and when (T6.2); every other tick (sheets, notes...) stays in this browser.
  const findingIds = useMemo(() => new Set(findings.map((f) => f.id)), [findings]);
  const checkedAll = useMemo(() => new Set([...checked].filter((k) => !findingIds.has(k)).concat(findings.filter((f) => f.decided).map((f) => f.id))), [checked, findings, findingIds]);
  const reloadFindings = findingRows.reload;
  const toggleAll = useCallback((key: string) => {
    const f = findings.find((x) => x.id === key);
    if (!f) { toggle(key); return; }
    api.decideFinding(f.rowId, { decision: f.decided ? "reopened" : "confirmed" }).catch(() => {}).finally(() => { reloadFindings(); });
  }, [findings, toggle, reloadFindings]);
  const lookups = useMemo(() => {
    const sealFlag = (pageId: string, box?: Box | null) => sealExpiryAt(findings, pageId, box);
    const topics = comparedTopics(findings);
    return {
      sealFlag,
      needsCheck: (s: Sheet) => s.confidence !== "high" || sheetFlags(s.flags).length > 0 || !!sealFlag(s.page_id),
      linkFinding: (l: LinkRow) => findingAt(findings, l.kind === "reference" ? "references" : "report_citations", l.page_id, l.box, l.text,
        (f) => l.kind !== "reference" || f.info.status === l.info.status),   // a reference finding names the status it is about
      isCompareTodo: (topic: string) => topics.has(topic),
    };
  }, [findings]);

  const value: ProjectData = {
    id, project, documents, sheets, links, notes, regions, facts, compare, findings, findingsApi: findingRows, comments, pages, sections,
    steps: stepStates(jobs), busy, checked: checkedAll, toggleChecked: toggleAll,
    refresh: () => invalidate(`p:${id}:`),
    ...index, ...lookups,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
