"""Report citations (docs/AGENTS.md §5): reports that a note cites but the submission does not contain, and
citations whose printed project number disagrees with the report they were matched to.

The reports/sheets steps only read the data: each `cites` link holds the printed text, the date and project
numbers it names, and the report it was matched to (by date, or by number). This agent does the judging, with the
same rules and the same sentences the Findings page used to build on its own (frontend/lib/refs.ts `citeStatus`).

Findings (one per citation, as before; several citations of one report share a fingerprint and are stored as one
row with all their places as evidence):
- `cite.not_submitted` (possible): the note names a report (a date or a project number) that matched no report here.
- `cite.number_differs` (possible): the note was matched to a report, but none of the project numbers it prints
  equals that report's own number.
A citation that matched a report whose number agrees (or that prints no number), and a note that mentions a report
without naming one, are not findings.

Fingerprint keys (never ids, pages or boxes):
- `cite.not_submitted`: the cited date (ISO, or empty) then the cited project numbers, sorted.
- `cite.number_differs`: the matched report's number (else its firm, else its title), its date, then the cited
  project numbers, sorted.
"""
import re

from .base import Agent, Finding

CLIP = 160   # characters of the note's text kept as the finding's second line

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def month_year(value):
    """"2020-07-14" -> "Jul 2020". A value that is not an ISO date is returned as it is; none gives ""."""
    if not value:
        return ""
    m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?(?:[T ].*)?", str(value).strip())
    if m and 1 <= int(m[2] or 1) <= 12 and 1 <= int(m[3] or 1) <= 31:
        return f"{_MONTHS[int(m[2] or 1) - 1]} {m[1]}"
    return value


def report_keys(doc):
    """What names a report in a fingerprint: its own number (else firm, else title) and its date."""
    return [doc.get("number") or doc.get("firm") or doc.get("title") or "", doc.get("date") or ""]


def _same_number(a, b):
    squash = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
    return squash(a) == squash(b)


def page_source(page):
    """Where a page's text came from, for evidence: the PDF's own text layer, else OCR, else the image."""
    if not page:
        return "pdf"
    return "pdf" if page["pdf_words"] else "ocr" if page["ocr_words"] else "image"


class ReportCitations(Agent):
    id = "report_citations"
    version = "1"
    discipline = "geotech"
    config_schema = {}

    def run(self, ctx, config):
        docs = {d["id"]: d for d in ctx.documents()}
        pages = {p["id"]: p for p in ctx.pages()}
        out = []
        for link in ctx.links(kind="cites"):
            parsed = link.get("target") or {}
            numbers = list(parsed.get("numbers") or [])
            doc = docs.get(link["to_document_id"]) if link["to_document_id"] else None
            if doc:
                if not (numbers and doc["number"] and not any(_same_number(n, doc["number"]) for n in numbers)):
                    continue   # the report is here and its number agrees (or none is printed)
                kind = "cite.number_differs"
                when = f"{month_year(doc['date'])} " if doc["date"] else ""
                sentence = f"Cites the {when}report as project {' / '.join(numbers)}; that report is numbered {doc['number']}."
                keys = [*report_keys(doc), *sorted(numbers)]
            elif parsed.get("date") or numbers:
                kind = "cite.not_submitted"
                dated = f" dated {parsed['date']}" if parsed.get("date") else ""
                project = f" (project {' / '.join(numbers)})" if numbers else ""
                sentence = f"Cites a report{dated}{project} that is not in this submission."
                keys = [parsed.get("date") or "", *sorted(numbers)]
            else:
                continue   # mentions a report without naming one: nothing to match
            page = pages.get(link["page_id"])
            text = link["text"]
            home = docs.get(page["document_id"]) if page else None
            role = "report" if home and home["kind"] != "drawing_set" else "drawing"   # a report can cite another report
            evidence = [{"document_id": page["document_id"] if page else None, "page_id": link["page_id"], "box": link["box"],
                         "quote": text, "source": page_source(page), "role": role}]
            out.append(Finding(
                kind, "possible", sentence, evidence, keys,
                group_key=f"{kind}|{'|'.join(keys)}",
                info={"note": text[:CLIP].rstrip() + "…" if len(text) > CLIP else text,
                      "cited_date": parsed.get("date"), "cited_numbers": numbers,
                      "report": {"number": doc["number"], "date": doc["date"], "firm": doc["firm"]} if doc else None}))
        return out
