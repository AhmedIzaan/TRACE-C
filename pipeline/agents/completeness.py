"""The `completeness` agent (docs/AGENTS.md §5, T0.9): is the package what the application says it should be?

Intake already runs county checks when a file is uploaded (`pipeline/intake.py`) and shows them as warnings. Most of
them are about file quality or are redone better later in extraction (scanned pages are OCR'd, sheet numbers are read
from images, seals and the sheet index have their own agents). This agent keeps the intake checks that are about the
package and are still true once extraction is done, and reads them from stored data only:

| kind                          | severity            | keys                     | when |
| complete.slot_empty           | issue / possible    | slot                     | a slot the application requires (`ctx.slots()`: its `required_if` is true for the answers) has no usable file. issue when the slot's `if_missing` is blocked, possible when it is warning |
| complete.wrong_type           | possible            | slot, file name          | most pages of a file are the wrong kind for its slot (a drawing set where reports go, or reports where drawings go) |
| complete.duplicate_file       | possible            | file sha256              | two files of the version have identical bytes |
| complete.report_not_submitted | possible            | the word REPORT          | the drawings mention a report without naming it and no report is in the set at all |

Which slots exist, which are required and why comes from `ctx.slots()` (the slots of the config version the application pins, else the
default template: `backend/app/slots.py`); this agent holds no slot list. The kind of document a slot takes is the slot's `kind`
(`drawings`, `report`, `other`).
Evidence: a missing slot has no page, so its evidence is the application answer(s) its condition reads, named by form field
(`source: "form"`, no document or page). The others point at the first page of the file, or at the notes.

What this agent leaves to others (so a reviewer sees each problem once):
- a report the drawings name (date or project number) that was not submitted, or whose number differs: `report_citations`;
- expired seals: `seals`; duplicate or missing sheet numbers and the sheet index: `sheet_index`;
- `report_not_submitted` is skipped when `report_citations` already has a named citation with no report, and when the
  report slot (kind `report`) is already reported empty.

"Right document type" is as fine as step 2 can tell: a drawing set or a report (by page size). Whether a report is
geotechnical or a calculation is not stored.

Fingerprint keys are upper-cased by `fingerprint`; never ids, pages or boxes.
"""
from .base import Agent, Finding
from .report_citations import page_source

WRONG_SHARE = 0.5   # more than this share of a file's pages of the wrong kind: wrong slot
NOTES_SHOWN = 10    # notes kept as evidence of an unnamed report mention

# slot kind -> the kind of document step 2 makes from the pages that belong in it ("drawing_set" or "report", which is everything that
# is not a drawing set); a slot of kind `other` takes anything.
DOCUMENT_KIND = {"drawings": "drawing_set", "report": "report"}

LEVEL_SEVERITY = {"blocked": "issue", "warning": "possible"}


def _evidence(page, quote):
    return {"document_id": page["document_id"] if page else None, "page_id": page["id"] if page else None, "box": None,
            "quote": quote, "source": page_source(page), "role": "drawing"}


class CompletenessAgent(Agent):
    id = "completeness"
    version = "2"          # 2: slots from ctx.slots() (T2.3); sentences name the condition in words
    discipline = "completeness"
    config_schema = {}

    def run(self, ctx, config):
        files = ctx.files()
        docs = ctx.documents()
        pages = ctx.pages()
        first_page = {}
        for p in pages:
            first_page.setdefault(p["file_id"], p)
        slots = ctx.slots()
        empty = self._slots(slots, files)
        empty_keys = {f.keys[0] for f in empty}
        report_slot_empty = any(s["kind"] == "report" and s["key"] in empty_keys for s in slots)
        return (empty + self._types(slots, files, docs, first_page) + self._duplicates(files, first_page)
                + self._unnamed_report(ctx, docs, pages, report_slot_empty))

    # a required slot with nothing in it
    def _slots(self, slots, files):
        have = {f["slot"] for f in files if f["status"] != "blocked"}
        out = []
        for slot in slots:
            if not slot["required"] or slot["key"] in have:
                continue
            answers = [f"{f['label']}: {f['shown']}" for f in slot["fields"]]
            quote = "; ".join(answers) or slot["reason"]
            because = slot["reason"][0].lower() + slot["reason"][1:]
            out.append(Finding(
                "complete.slot_empty", LEVEL_SEVERITY[slot["if_missing"]], f"Required document missing: {slot['label']} ({because}).",
                [{"document_id": None, "page_id": None, "box": None, "quote": quote, "source": "form", "role": "application"}],
                [slot["key"]], info={"slot": slot["key"], "slot_name": slot["label"], "because": because,
                                     "fields": [f["name"] for f in slot["fields"]]}))
        return out

    # a file whose pages are mostly the wrong kind for its slot
    def _types(self, slots, files, docs, first_page):
        out = []
        for f in files:
            slot = next((s for s in slots if s["key"] == f["slot"]), None)
            want = DOCUMENT_KIND.get(slot["kind"]) if slot else None
            mine = [d for d in docs if d["file_id"] == f["id"]]
            total = sum(d["last_page"] - d["first_page"] + 1 for d in mine)
            if f["status"] == "blocked" or not want or not total:
                continue
            wrong = sum(d["last_page"] - d["first_page"] + 1 for d in mine if (d["kind"] == "drawing_set") != (want == "drawing_set"))
            if wrong / total <= WRONG_SHARE:
                continue
            slot_name = slot["label"]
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
