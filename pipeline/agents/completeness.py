"""The `completeness` agent (docs/AGENTS.md §5, T0.9): is the package what the application says it should be?

Intake already runs county checks when a file is uploaded (`pipeline/intake.py`) and shows them as warnings. Most of
them are about file quality or are redone better later in extraction (scanned pages are OCR'd, sheet numbers are read
from images, seals and the sheet index have their own agents). This agent keeps the intake checks that are about the
package and are still true once extraction is done, and reads them from stored data only:

| kind                          | severity            | keys                     | when |
| complete.slot_empty           | issue / possible    | slot                     | a slot the application requires (`intake.required_slots`) has no usable file. issue when intake would block, possible when it only warns |
| complete.wrong_type           | possible            | slot, file name          | most pages of a file are the wrong kind for its slot (a drawing set where reports go, or reports where drawings go) |
| complete.duplicate_file       | possible            | file sha256              | two files of the version have identical bytes |
| complete.report_not_submitted | possible            | the word REPORT          | the drawings mention a report without naming it and no report is in the set at all |

Which slots are required, and why, is `intake.required_slots` / `intake.REQUIRED_BECAUSE` (one place for the rules).
Evidence: a missing slot has no page, so its evidence is the application answer that requires it
(`source: "form"`, no document or page). The others point at the first page of the file, or at the notes.

What this agent leaves to others (so a reviewer sees each problem once):
- a report the drawings name (date or project number) that was not submitted, or whose number differs: `report_citations`;
- expired seals: `seals`; duplicate or missing sheet numbers and the sheet index: `sheet_index`;
- `report_not_submitted` is skipped when `report_citations` already has a named citation with no report, and when the
  geotechnical report slot is already reported empty.

"Right document type" is as fine as step 2 can tell: a drawing set or a report (by page size). Whether a report is
geotechnical or a calculation is not stored.

Fingerprint keys are upper-cased by `fingerprint`; never ids, pages or boxes.
"""
from pipeline import intake

from .base import Agent, Finding
from .report_citations import page_source

WRONG_SHARE = 0.5   # more than this share of a file's pages of the wrong kind: wrong slot
NOTES_SHOWN = 10    # notes kept as evidence of an unnamed report mention

# slot -> the kind of document step 2 makes from the pages that belong in it.
# "drawing_set" or "report" (everything that is not a drawing set); slots not listed take anything.
SLOT_KIND = {"drawings": "drawing_set", "geotech_report": "report", "structural_calcs": "report", "correction_response": "report"}

LEVEL_SEVERITY = {"blocked": "issue", "warning": "possible"}


def _evidence(page, quote):
    return {"document_id": page["document_id"] if page else None, "page_id": page["id"] if page else None, "box": None,
            "quote": quote, "source": page_source(page), "role": "drawing"}


class CompletenessAgent(Agent):
    id = "completeness"
    version = "1"
    discipline = "completeness"
    config_schema = {}

    def run(self, ctx, config):
        files = ctx.files()
        docs = ctx.documents()
        pages = ctx.pages()
        first_page = {}
        for p in pages:
            first_page.setdefault(p["file_id"], p)
        empty = self._slots(ctx.application, files)
        geotech_empty = any(f.keys == ["geotech_report"] for f in empty)
        return (empty + self._types(files, docs, first_page) + self._duplicates(files, first_page)
                + self._unnamed_report(ctx, docs, pages, geotech_empty))

    # a required slot with nothing in it
    def _slots(self, application, files):
        have = {f["slot"] for f in files if f["status"] != "blocked"}
        out = []
        for slot, level in intake.required_slots(application).items():
            if slot in have:
                continue
            field, label, because = intake.REQUIRED_BECAUSE[slot]
            value = application.get(field) if field else None
            quote = f"{label}: {'Yes' if value is True else value}" if field else because[0].upper() + because[1:]
            sentence = f"Required document missing: {intake.SLOTS[slot]} ({because})."
            out.append(Finding(
                "complete.slot_empty", LEVEL_SEVERITY[level], sentence,
                [{"document_id": None, "page_id": None, "box": None, "quote": quote, "source": "form", "role": "application"}],
                [slot], info={"slot": slot, "slot_name": intake.SLOTS[slot], "because": because}))
        return out

    # a file whose pages are mostly the wrong kind for its slot
    def _types(self, files, docs, first_page):
        out = []
        for f in files:
            want = SLOT_KIND.get(f["slot"])
            mine = [d for d in docs if d["file_id"] == f["id"]]
            total = sum(d["last_page"] - d["first_page"] + 1 for d in mine)
            if f["status"] == "blocked" or not want or not total:
                continue
            wrong = sum(d["last_page"] - d["first_page"] + 1 for d in mine if (d["kind"] == "drawing_set") != (want == "drawing_set"))
            if wrong / total <= WRONG_SHARE:
                continue
            slot_name = intake.SLOTS[f["slot"]]
            if want == "drawing_set":
                sentence = f"\"{f['name']}\" is in the {slot_name} slot but {wrong} of its {total} pages are not drawing size (11x17 or larger). Is this the right slot?"
            else:
                sentence = f"\"{f['name']}\" is in the {slot_name} slot but {wrong} of its {total} pages are drawing size (11x17 or larger). Is this the right slot?"
            title = next((d["title"] for d in mine if d["title"]), None)
            out.append(Finding(
                "complete.wrong_type", "possible", sentence, [_evidence(first_page.get(f["id"]), title or f["name"])],
                [f["slot"], f["name"]], info={"slot": f["slot"], "file": f["name"], "pages": total, "wrong_pages": wrong}))
        return out

    # the same file twice
    def _duplicates(self, files, first_page):
        seen, out = {}, {}
        for f in files:
            if f["sha256"] in seen:
                out.setdefault(f["sha256"], [seen[f["sha256"]]]).append(f)
            else:
                seen[f["sha256"]] = f
        findings = []
        for sha, group in out.items():
            names = [f["name"] for f in group]
            copies = " and ".join('"' + n + '"' for n in names[1:])
            sentence = f'{copies} {"is" if len(names) == 2 else "are"} the same file as "{names[0]}".'
            findings.append(Finding(
                "complete.duplicate_file", "possible", sentence, [_evidence(first_page.get(f["id"]), f["name"]) for f in group],
                [sha], info={"files": names, "sha256": sha}))
        return findings

    # notes that point at "the report" in a set with no report at all
    def _unnamed_report(self, ctx, docs, pages, geotech_slot_reported):
        if geotech_slot_reported or any(d["kind"] != "drawing_set" for d in docs):
            return []
        cites = [l for l in ctx.links(kind="cites") if not l["to_document_id"]]
        if not cites or any((l["target"] or {}).get("date") or (l["target"] or {}).get("numbers") for l in cites):
            return []   # a named report: report_citations says it
        by_page = {p["id"]: p for p in pages}
        evidence = [{"document_id": by_page[l["page_id"]]["document_id"], "page_id": l["page_id"], "box": l["box"], "quote": l["text"],
                     "source": page_source(by_page[l["page_id"]]), "role": "drawing"} for l in cites[:NOTES_SHOWN]]
        return [Finding(
            "complete.report_not_submitted", "possible",
            f"The drawings refer to a report in {len(cites)} {'note' if len(cites) == 1 else 'notes'}, but no report is in this submission.",
            evidence, ["REPORT"], info={"notes": len(cites)})]
