import { CheckmarkFilled, ErrorFilled, InformationFilled, WarningAltFilled } from "@carbon/icons-react";
import type { ComponentType } from "react";
import type { DocumentRow, LinkRow, RefStatus } from "./api";
import { fmtMonth } from "./format";
import type { TagTone } from "@/components/ui";

type Icon = ComponentType<{ size?: number | string; "aria-hidden"?: boolean }>;

export type RefMeta = { label: string; tone: TagTone; icon: Icon; todo: boolean; rank: number };

/** The states the backend gives a drawn reference, in the order a reviewer should meet them. */
export const REF_STATUS: Record<RefStatus, RefMeta> = {
  not_in_set: { label: "Sheet missing", tone: "red", icon: ErrorFilled, todo: true, rank: 0 },
  detail_missing: { label: "Detail not found", tone: "red", icon: ErrorFilled, todo: true, rank: 1 },
  number_typo: { label: "Number written wrong", tone: "yellow", icon: WarningAltFilled, todo: true, rank: 2 },
  discipline_missing: { label: "Discipline not in set", tone: "yellow", icon: WarningAltFilled, todo: true, rank: 3 },
  unclear: { label: "Unclear callout", tone: "gray", icon: InformationFilled, todo: false, rank: 4 },
  discipline: { label: "Other discipline", tone: "gray", icon: InformationFilled, todo: false, rank: 5 },
  sheet: { label: "Goes to sheet", tone: "green", icon: CheckmarkFilled, todo: false, rank: 6 },
  view: { label: "Goes to view", tone: "green", icon: CheckmarkFilled, todo: false, rank: 7 },
};
export const ORDERED_REF_STATUS = (Object.keys(REF_STATUS) as RefStatus[]).sort((a, b) => REF_STATUS[a].rank - REF_STATUS[b].rank);
export const INFO_ICON = InformationFilled;

/** Older results carry only `resolved`; fall back to that so the page still works. */
export const refStatus = (l: LinkRow): RefStatus => l.info.status ?? (l.resolved ? "sheet" : "not_in_set");

const pageSpan = (pages: number[]) => {
  const sorted = [...pages].sort((a, b) => a - b);
  const first = sorted[0];
  const last = sorted[sorted.length - 1];
  return sorted.length === 0 ? "" : first === last ? `p. ${first}` : `pp. ${first}–${last}`;
};

/** One plain sentence about what is wrong, or what it points to. `name` turns a page number into a sheet number if known. */
export function refSentence(l: LinkRow, name: (page: number) => string): { text: string; sub?: string } {
  const status = refStatus(l);
  const target = l.target ? `sheet ${l.target}` : "a sheet";
  switch (status) {
    case "not_in_set":
      return {
        text: `Points to ${target}, which is not in this set.`,
        sub: l.info.in_index ? "The sheet index lists it, but no submitted page carries that number." : "It is not in the sheet index either.",
      };
    case "detail_missing":
      return {
        text: `Points to detail ${l.detail ?? ""} on ${l.target ?? "a sheet"}${l.to_page ? ` (${name(l.to_page)})` : ""}, but no view with that label was found there.`.replace("detail  on", "a detail on"),
        sub: l.info.detail_unchecked ? "The views on that sheet were not read, so this could not be checked." : "Open the sheet to see whether the detail is labelled differently.",
      };
    case "number_typo": {
      const to = l.to_page ? name(l.to_page) : "a sheet in the set";
      return {
        text: `Points to ${target}, which is not in the set. It is most likely ${to}, with the number written short.`,
        sub: !l.detail || l.info.detail_found === undefined ? undefined
          : l.info.detail_found ? `Detail ${l.detail} is on that sheet.` : `Detail ${l.detail} was not found on that sheet either.`,
      };
    }
    case "unclear":
      return {
        text: `Names ${l.detail ? `“${l.detail}”` : "something"} with no sheet number, and no view on this sheet has that label.`,
        sub: "It may be a note to the contractor rather than a drawing reference.",
      };
    case "discipline_missing": {
      const who = l.info.discipline ? l.info.discipline.toLowerCase() : "another discipline's";
      return { text: `Points to the ${who} plans, but the set has no ${who} sheets.`, sub: "They may be a separate submittal. Confirm they were provided." };
    }
    case "discipline": {
      const pages = l.info.sheets ?? [];
      const who = l.info.discipline ? l.info.discipline.toLowerCase() : "another discipline";
      return {
        text: `Points to the ${who} plans${pages.length ? ` (${pages.length} sheets, ${pageSpan(pages)})` : ""}.`,
        sub: "No single sheet is named, so there is nothing more to check.",
      };
    }
    case "view":
      return { text: `Goes to detail ${l.detail ?? ""} on ${l.target ?? "a sheet"}${l.to_page ? ` (${name(l.to_page)})` : ""}.`.replace("detail  on", "a detail on") };
    default:
      return { text: `Goes to ${target}${l.to_page ? ` (${name(l.to_page)})` : ""}.` };
  }
}

export type CiteMeta = { key: "ok" | "number" | "missing" | "vague"; label: string; tone: TagTone; icon: Icon; todo: boolean; text: string };
const norm = (n: string) => n.toLowerCase().replace(/[^a-z0-9]/g, "");

/** A report citation: does the cited report exist here, and does its number agree with what the note prints? */
export function citeStatus(l: LinkRow, doc: DocumentRow | undefined): CiteMeta {
  const parsed = l.parsed as { date?: string | null; numbers?: string[] };
  const numbers = parsed.numbers ?? [];
  if (doc) {
    if (numbers.length && doc.number && !numbers.some((n) => norm(n) === norm(doc.number!))) {
      return {
        key: "number", label: "Number differs", tone: "yellow", icon: WarningAltFilled, todo: true,
        text: `Cites the ${doc.date ? `${fmtMonth(doc.date)} ` : ""}report as project ${numbers.join(" / ")}; that report is numbered ${doc.number}.`,
      };
    }
    return { key: "ok", label: "Report found", tone: "green", icon: CheckmarkFilled, todo: false, text: `Matches ${doc.firm ?? doc.title ?? doc.file_name}${doc.date ? `, ${fmtMonth(doc.date)}` : ""}.` };
  }
  if (parsed.date || numbers.length) {
    return {
      key: "missing", label: "Not in submission", tone: "yellow", icon: WarningAltFilled, todo: true,
      text: `Cites a report${parsed.date ? ` dated ${parsed.date}` : ""}${numbers.length ? ` (project ${numbers.join(" / ")})` : ""} that is not in this submission.`,
    };
  }
  return { key: "vague", label: "No report named", tone: "gray", icon: InformationFilled, todo: false, text: "Mentions a report without naming one, so there is nothing to match." };
}
