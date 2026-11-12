"""The `sheet_index` agent (docs/AGENTS.md §5, T0.9): the drawing set's sheet index against the sheets in the set, and
the sheet numbers themselves.

The sheets step stores the number read from each sheet's title block, and the sheet index as a table region whose first
column holds sheet numbers. This agent reads those. (It does not use `sheet.sources.index`, the row the step matched to
each sheet: sets extracted before the index table was stored have sheets with no match that are on the index in fact.) It replaces the intake warnings `index_mismatch`, `sheet_number_missing` and
`duplicate_sheet_numbers`, which at intake could only look at the PDF's text layer (sheet numbers on scanned sheets were
unknown then, so they listed sheets that are in fact there).

Findings (one drawing set at a time; numbers compare as `plain`, so C2 and C-2 are the same sheet):
| kind                    | severity | keys                                          | when |
| sheet.not_in_index      | possible | sheet number                                  | the set has a stored index and this sheet is not on it |
| sheet.index_lists_missing | possible | listed sheet number                         | the index lists a sheet that is not in the set, and its row does not say the sheet is left out |
| sheet.duplicate_number  | possible | sheet number                                  | one number on more than one page of the same drawing set |
| sheet.number_missing    | possible | sheet title, else file name and page number   | a sheet page has no number |

Left out on purpose:
- Index rows whose title says the sheet is not part of this set (words in `data/sheets.yaml: index_omitted`, e.g. a
  sheet listed as omitted) are not findings.
- Gaps in numbering (S-101, S-103) are not findings: sets leave numbers out on purpose, so a gap alone is not wrong.
- Index titles that differ from the sheet's title: the sheets step flags them, but nearly all are abbreviations.
- A set with no index at all: nothing to compare, so no finding.
- Both index checks need the index table, which exists only when the sheets step stored it (a set extracted without
  region reads has none): then only the duplicate and missing-number checks run.

Evidence: the sheet's number on its page (`number_box`); for index rows the index table on its page.
"""
import re
from collections import defaultdict

from pipeline import grounding
from pipeline.sheet_structure import plain, vocab

from .base import Agent, Finding
from .report_citations import page_source


def _omitted(title):
    words = vocab()["index_omitted"]
    return bool(title) and re.search(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", title.upper()) is not None


def _source(sheet, page):
    seen = ((sheet.get("sources") or {}).get("number_text") or {}).get("source")
    return {"pdf": "pdf", "annotation": "pdf", "ocr": "ocr", "image": "image"}.get(seen) or page_source(page)


class SheetIndexAgent(Agent):
    id = "sheet_index"
    version = "1"
    discipline = "building"
    config_schema = {}

    def run(self, ctx, config):
        pages = {p["id"]: p for p in ctx.pages()}
        tables = [r for r in ctx.regions(kind="table") if (r["info"] or {}).get("table")]
        by_doc = defaultdict(list)
        for s in ctx.sheets():
            by_doc[s["document_id"]].append(s)
        out = []
        for doc_id, sheets in by_doc.items():
            out += self._numbers(sheets, pages)
            out += self._index(sheets, [t for t in tables if (pages.get(t["page_id"]) or {}).get("document_id") == doc_id], pages)
        return out

    def _evidence(self, sheet, pages):
        page = pages.get(sheet["page_id"])
        return {"document_id": page["document_id"] if page else sheet["document_id"], "page_id": sheet["page_id"], "box": sheet["number_box"],
                "quote": sheet["number"] or sheet["title"] or "", "source": _source(sheet, page), "role": "drawing"}

    def _numbers(self, sheets, pages):
        """Duplicate numbers and pages with no number."""
        out = []
        named = defaultdict(list)
        for s in sheets:
            if s["number"]:
                named[plain(s["number"])].append(s)
            else:
                key = s["title"] or f"{s['file_name']} {s['page']}"
                where = f"page {s['page']} of {s['file_name']}"
                out.append(Finding(
                    "sheet.number_missing", "possible", f"No sheet number found on {where}" + (f" ({s['title']})." if s["title"] else "."),
                    [self._evidence(s, pages)], [key], info={"title": s["title"]}))
        for key, group in named.items():
            if len(group) > 1:
                number = group[0]["number"]
                where = ", ".join(str(s["page"]) for s in group)
                out.append(Finding(
                    "sheet.duplicate_number", "possible", f"Sheet number {number} is used on {len(group)} pages ({where}).",
                    [self._evidence(s, pages) for s in group], [number], info={"number": number, "pages": [s["page"] for s in group]}))
        return out

    def _index(self, sheets, tables, pages):
        """The sheets the index does not list, and the index rows with no sheet."""
        numbers = [s["number"] for s in sheets if s["number"]]
        rows = grounding.index_rows([r["info"]["table"] for r in tables], numbers)
        if not rows:
            return []   # no index table was stored for this set: nothing to compare against
        region = next(r for r in tables if grounding.index_rows([r["info"]["table"]], numbers) == rows)
        out = []
        for s in sheets:
            if s["number"] and plain(s["number"]) not in rows:
                out.append(Finding(
                    "sheet.not_in_index", "possible", f"Sheet {s['number']} is in the set but not on the sheet index.",
                    [self._evidence(s, pages)], [s["number"]], info={"number": s["number"], "title": s["title"]}))
        have = {plain(n) for n in numbers}
        for key, (number, title, _) in rows.items():
            if key in have or _omitted(title):
                continue
            page = pages.get(region["page_id"])
            evidence = [{"document_id": page["document_id"] if page else None, "page_id": region["page_id"], "box": region["box"],
                         "quote": f"{number} {title or ''}".strip(), "source": page_source(page), "role": "drawing"}]
            out.append(Finding(
                "sheet.index_lists_missing", "possible", f"The sheet index lists {number}{f' ({title})' if title else ''}, which is not in the set.",
                evidence, [number], info={"number": number, "title": title}))
        return out
