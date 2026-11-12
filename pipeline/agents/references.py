"""The `references` agent (T0.6): drawn callouts that lead nowhere or somewhere doubtful.

A port of `frontend/lib/refs.ts` (statuses, sentences) and the references part of `frontend/lib/findings.ts`
(cause grouping, ordering). Version 1 gives exactly what the Findings page showed on Oaks; changes come later.
The status of each callout is decided at extraction (`pipeline/grounding.py`, stored in `link.info.status`); this
agent only picks the ones a reviewer must look at, groups callouts with the same cause and writes the sentence.

Kinds and severity (what the page showed as red / yellow):
- `ref.sheet_missing`      (status not_in_set)          issue     the sheet named is not in the set
- `ref.detail_missing`     (status detail_missing)      issue     the sheet is there, no view with that label on it
- `ref.number_typo`        (status number_typo)         possible  number written short, most likely another sheet
- `ref.discipline_missing` (status discipline_missing)  possible  "see architectural plans", the set has none
Other statuses (view, sheet, discipline, unclear) are fine or only informational and give no finding.

Fingerprint keys (letters and digits only, upper case; never ids, pages or boxes):
- sheet_missing:      [sheet number as written]
- detail_missing:     [sheet number as written, detail label]
- number_typo:        [sheet number as written, number of the sheet it most likely means]
- discipline_missing: [discipline named, or "OTHER"]
The group_key is the kind plus these keys. Callouts with the same cause are one finding: the evidence lists every
callout, the first is the main place.
Known edge: the page grouped detail_missing callouts by the page they resolved to, so two callouts to the same sheet
number that resolve to different pages are two findings here with one fingerprint (the step then merges them).
The same goes for number_typo to a sheet without a number. Not seen on any sample set.
"""
import re

from .base import Agent, Finding

# status -> (label shown to reviewers, kind, severity, order). Only these four give findings.
STATUS = {
    "not_in_set": ("Sheet missing", "ref.sheet_missing", "issue", 0),
    "detail_missing": ("Detail not found", "ref.detail_missing", "issue", 1),
    "number_typo": ("Number written wrong", "ref.number_typo", "possible", 2),
    "discipline_missing": ("Discipline not in set", "ref.discipline_missing", "possible", 3),
}


def _key(x):
    """Letters and digits only, upper case: "C-101" and "c101" are one sheet."""
    return re.sub(r"[^A-Z0-9]", "", (x or "").upper())


def _status(link):
    """Older results carry only `resolved`; fall back to that."""
    status = link["info"].get("status")
    return status if status is not None else ("sheet" if link["resolved"] else "not_in_set")


def _target(link):
    return (link["target"] or {}).get("sheet")


def _detail(link):
    return (link["target"] or {}).get("detail")


def _sentence(link, status, name):
    """(text, sub) for one callout. `name(page)` turns a page number into a sheet number where that helps."""
    info = link["info"]
    target_name = _target(link)
    target = f"sheet {target_name}" if target_name else "a sheet"
    detail = _detail(link)
    if status == "not_in_set":
        return (f"Points to {target}, which is not in this set.",
                "The sheet index lists it, but no submitted page carries that number." if info.get("in_index")
                else "It is not in the sheet index either.")
    if status == "detail_missing":
        to_page = f" ({name(link['to_page'])})" if link["to_page"] else ""
        text = f"Points to detail {detail or ''} on {target_name or 'a sheet'}{to_page}, but no view with that label was found there."
        return (text.replace("detail  on", "a detail on", 1),
                "The views on that sheet were not read, so this could not be checked." if info.get("detail_unchecked")
                else "Open the sheet to see whether the detail is labelled differently.")
    if status == "number_typo":
        to = name(link["to_page"]) if link["to_page"] else "a sheet in the set"
        if not detail or "detail_found" not in info:
            sub = None
        elif info["detail_found"]:
            sub = f"Detail {detail} is on that sheet."
        else:
            sub = f"Detail {detail} was not found on that sheet either."
        return f"Points to {target}, which is not in the set. It is most likely {to}, with the number written short.", sub
    if status == "discipline_missing":
        who = info["discipline"].lower() if info.get("discipline") else "another discipline's"
        return (f"Points to the {who} plans, but the set has no {who} sheets.",
                "They may be a separate submittal. Confirm they were provided.")
    raise ValueError(f"no sentence for status {status!r}")


def _cause(link, status):
    """What a finding is about: callouts with the same cause are one finding (every "see architectural drawings" in a
    set with no architectural sheets, every callout to the same missing sheet or detail)."""
    if status == "discipline_missing":
        return f"{status}|{_key(link['info'].get('discipline')) or 'other'}"
    if status == "detail_missing":
        return f"{status}|{link['to_page'] if link['to_page'] is not None else _key(_target(link))}|{_key(_detail(link))}"
    if status == "number_typo":
        return f"{status}|{_key(_target(link))}|{link['to_page']}"
    return f"{status}|{_key(_target(link))}"


def _where(sheet_by_page, link):
    """"S-101 · p. 31", or the file name when the page has no sheet number."""
    sheet = sheet_by_page.get(link["page_id"])
    return f"{sheet['number'] if sheet and sheet['number'] else link['file_name']} · p. {link['page']}"


def _shorten(text, n=70):
    return f"{text[:n].rstrip()}…" if len(text) > n else text


class ReferencesAgent(Agent):
    id = "references"
    version = "1"
    discipline = "structural"
    config_schema = {}

    def run(self, ctx, config):
        sheets = ctx.sheets()
        sheet_by_page = {s["page_id"]: s for s in sheets}
        doc_by_page = {p["id"]: p["document_id"] for p in ctx.pages()}

        groups = {}
        for link in ctx.links(kind="reference"):
            status = _status(link)
            if status in STATUS:
                groups.setdefault(_cause(link, status), []).append(link)

        found = []
        for refs in groups.values():
            link = refs[0]
            status = _status(link)
            label, kind, severity, order = STATUS[status]

            def sheet_on(page):
                return next((s for s in sheets if s["page"] == page and s["file_name"] == link["file_name"]), None)

            def name(page):   # a mistyped number: name the sheet it most likely means, "L-2.50 (p. 6)"
                sheet = sheet_on(page)
                return f"{sheet['number']} (p. {page})" if sheet and sheet["number"] and status == "number_typo" else f"p. {page}"

            text, sub = _sentence(link, status, name)
            n = len(refs)
            if n == 1:
                sentence = f"“{link['text']}” {text[:1].lower()}{text[1:]}"
            else:
                sentence = f"{n} {'notes' if status == 'discipline_missing' else 'callouts'} {re.sub('^Points', 'point', text)}"
                quotes = list(dict.fromkeys(r["text"] for r in refs))
                shown = "; ".join(f"“{_shorten(q)}”" for q in quotes[:3])
                more = f" and {len(quotes) - 3} more" if len(quotes) > 3 else ""
                sub = " ".join(x for x in [sub, f"{shown}{more}."] if x)

            if status == "discipline_missing":
                keys = [_key(link["info"].get("discipline")) or "OTHER"]
            elif status == "detail_missing":
                keys = [_key(_target(link)), _key(_detail(link))]
            elif status == "number_typo":
                to = sheet_on(link["to_page"])
                keys = [_key(_target(link)), _key(to["number"] if to else None)]
            else:
                keys = [_key(_target(link))]

            evidence = [{"document_id": doc_by_page.get(r["page_id"]), "page_id": r["page_id"], "box": r["box"],
                         "quote": r["text"], "source": r["info"].get("source") or "pdf", "role": "drawing"} for r in refs]
            found.append((order * 1000 - n, Finding(
                kind, severity, sentence, evidence, keys, group_key="|".join([kind, *keys]),
                info={"status": status, "label": label, "sub": sub, "count": n, "where": _where(sheet_by_page, link)})))
        return [f for _, f in sorted(found, key=lambda x: x[0])]   # by status, larger groups first
