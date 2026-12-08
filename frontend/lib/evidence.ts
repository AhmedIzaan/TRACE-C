"use client";

import {
  Catalog, Compare, DocumentMultiple_01, Link as LinkIcon, Notebook, Table, Version,
} from "@/components/icons";
import type { Icon as IconComponent } from "@/components/icons";
import { factNeedsCheck, noteNeedsCheck, useProjectData } from "@/lib/data";

export type EvidenceTab = { href: string; label: string; icon: IconComponent; todo?: number };

/** The pages that back the findings up, as one set: what each shows and how much of it is still to check. The side menu has one "Evidence"
 *  entry (the sum), the tab strip over each page has these. */
export function useEvidenceTabs(): EvidenceTab[] {
  const { id, project, sheets, links, notes, facts, compare, documents, checked, needsCheck, linkFinding, isCompareTodo } = useProjectData();
  const base = `/projects/${id}`;
  const count = <T,>(list: T[] | undefined, test: (t: T) => boolean, tick: (t: T) => string) =>
    list && list.length > 0 ? list.filter((t) => test(t) && !checked.has(tick(t))).length : undefined;     // an empty list means nothing was extracted: no green check for work that never ran
  const drawingDoc = new Set((documents.data ?? []).filter((d) => d.kind === "drawing_set").map((d) => d.id));
  return [
    { href: `${base}/sheets`, label: "Sheets", icon: DocumentMultiple_01, todo: count(sheets.data, needsCheck, (s) => `sheet:${s.id}`) },
    { href: `${base}/references`, label: "References", icon: LinkIcon, todo: count(links.data, (l) => l.kind === "reference" && !!linkFinding(l), (l) => `link:${l.id}`) },
    { href: `${base}/notes`, label: "Drawing notes", icon: Notebook, todo: count(notes.data, noteNeedsCheck, (n) => `note:${n.id}`) },
    { href: `${base}/values`, label: "Design values", icon: Table, todo: count(facts.data?.filter((f) => drawingDoc.has(f.document_id)), factNeedsCheck, (f) => f.id) },
    { href: `${base}/reports`, label: "Report outlines", icon: Catalog },
    { href: `${base}/compare`, label: "Compare", icon: Compare, todo: count(compare.data, (r) => isCompareTodo(r.topic), (r) => `cmp:${r.topic}`) },
    ...((project.data?.cycle ?? 1) > 1 ? [{ href: `${base}/versions`, label: "Versions", icon: Version } as EvidenceTab] : []),
  ];
}
