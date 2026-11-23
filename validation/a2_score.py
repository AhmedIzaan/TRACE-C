"""A2 score (steps 2-4): compare the API's structure output with a human-checked answer key.

Usage: python validation/a2_score.py <answer key yaml> <project id> [api url]

For each category it prints found / correct / missed (and extra where that makes sense), then the
misses and wrong items so they can be looked at on the page previews. Endpoints not built yet are
reported as such. Scoring rules:
- documents and parts: kind and page range must match exactly; title/firm/number by containment,
  date exactly.
- sheets: by page; number exact, title ignoring case, spacing and punctuation ("&" = "AND").
- references: by page and target sheet; correct when the resolved page matches (null = must stay
  unresolved).
- sections: by title, page within +-1; number must match where the key gives one.
- statements: by page + heading; each expected note label (1..N or a..x) must be present.
- citations: by page, best text overlap; correct when it points at the right file (null = missing
  from the package, must be flagged unresolved).
"""
import re
import string
from pathlib import Path
import sys
from collections import defaultdict

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from devlogin import headers  # noqa: E402  logs in as the dev admin (scripts/seed_dev.py)
import yaml

PAGE_TOLERANCE = 1  # sections: a heading found one page off still counts (TOC page vs. body page)


def norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper().replace("&", "AND"))


def tokens(text):
    return set(re.findall(r"[a-z0-9]{2,}", str(text or "").lower()))


def overlap(a, b):
    a, b = tokens(a), tokens(b)
    return len(a & b) / (len(a) or 1)


class Score:
    def __init__(self, name):
        self.name, self.expected, self.found, self.correct, self.extra, self.notes = name, 0, 0, 0, 0, []

    def item(self, found, correct, label):
        self.expected += 1
        self.found += bool(found)
        self.correct += bool(found and correct)
        if not found:
            self.notes.append(f"missed  {label}")
        elif not correct:
            self.notes.append(f"wrong   {label}")

    def line(self):
        pct = f"{100 * self.correct / self.expected:.0f}%" if self.expected else "-"
        extra = f", extra {self.extra}" if self.extra else ""
        return (f"{self.name:<12} expected {self.expected:>3}, found {self.found:>3}, correct {self.correct:>3} ({pct})"
                f", missed {self.expected - self.found}{extra}")


def get(api, path):
    r = requests.get(f"{api}{path}", headers=headers(api), timeout=60)
    return None if r.status_code == 404 else r.raise_for_status() or r.json()


def labels(entry):
    if "numbers" in entry:
        return [str(n) for n in range(1, entry["numbers"] + 1)]
    first, last = entry["letters"]
    letters = string.ascii_lowercase
    return list(letters[letters.index(first):letters.index(last) + 1])


def score_documents(key, docs, s_doc, s_part):
    for fname, f in key.items():
        mine = [d for d in docs if d["file_name"] == fname]
        for want in f.get("documents", []):
            got = next((d for d in mine if d["kind"] == want["kind"]
                        and [d["first_page"], d["last_page"]] == want["pages"]), None)
            ok = got is not None and all(
                (str(got.get(k) or "") == str(want[k])) if k == "date" else norm(want[k]) in norm(got.get(k))
                for k in ("title", "firm", "number", "date") if k in want)
            s_doc.item(got, ok, f"{fname} {want['kind']} {want['pages']}"
                       + (f" -> got {got and {k: got.get(k) for k in ('title', 'firm', 'number', 'date')}}" if got and not ok else ""))
            parts = (got or {}).get("parts") or []
            for part in want.get("parts", []):
                hit = next((p for p in parts if p["kind"] == part["kind"]
                            and [p["first_page"], p["last_page"]] == part["pages"]), None)
                ok = hit is not None and ("label" not in part or norm(hit.get("label")) == norm(part["label"]))
                s_part.item(hit, ok, f"{fname} {part['kind']} {part.get('label', '')} {part['pages']}")
        s_doc.extra += max(0, len(mine) - len(f.get("documents", [])))


def score_sheets(key, sheets, score):
    for fname, f in key.items():
        mine = {s["page"]: s for s in sheets if s["file_name"] == fname}
        for want in f.get("sheets", []):
            got = mine.get(want["page"])
            ok = got is not None and norm(got.get("number")) == norm(want["number"]) \
                and norm(got.get("title")) == norm(want["title"]) \
                and (want.get("seal") is None or bool(got.get("seal")) == want["seal"])
            score.item(got and got.get("number"), ok, f"{fname} p{want['page']} {want['number']} {want['title']}"
                       + (f" -> got {got.get('number')} / {got.get('title')} seal={got.get('seal')}" if got and not ok else ""))


def score_links(key, links, field, kind, score):
    for fname, f in key.items():
        pool = defaultdict(list)
        for link in links:
            if link["file_name"] == fname and link["kind"] == kind:
                pool[link["page"]].append(link)
        for want in f.get(field, []):
            cands = pool[want["page"]]
            if kind == "reference" and want.get("sheet"):
                cands = sorted((c for c in cands if norm(c.get("target")) == norm(want["sheet"])),
                               key=lambda c: c.get("to_page") != want["to_page"])
            else:
                cands = sorted(cands, key=lambda c: -overlap(want["text"], c.get("text")))
                cands = [c for c in cands if overlap(want["text"], c.get("text")) >= 0.3]
            got = cands[0] if cands else None
            if got:
                pool[want["page"]].remove(got)
            if kind == "reference":
                ok = got is not None and got.get("to_page") == want["to_page"] and (want["to_page"] is not None or not got.get("resolved"))
            else:
                ok = got is not None and got.get("to_file") == want["to_file"] and (want["to_file"] is not None or not got.get("resolved"))
            score.item(got, ok, f"{fname} p{want['page']} {want['text'][:60]!r}"
                       + (f" -> got to_page={got.get('to_page')} to_file={got.get('to_file')}" if got and not ok else ""))
        if kind != "reference":  # reference keys are samples (sheets have many more callouts): extras are not errors
            score.extra += sum(len(v) for v in pool.values())


def score_sections(key, docs, api, score):
    for fname, f in key.items():
        if "sections" not in f:
            continue
        found = []
        for d in docs:
            if d["file_name"] == fname:
                found += get(api, f"/documents/{d['id']}/sections") or []
        left = list(found)
        for want in f["sections"]:
            hits = [s for s in left if norm(s["title"]) == norm(want["title"]) and abs(s["page"] - want["page"]) <= PAGE_TOLERANCE]
            got = min(hits, key=lambda s: abs(s["page"] - want["page"])) if hits else None
            if got:
                left.remove(got)
            ok = got is not None and (want["number"] is None or norm(got.get("number")) == norm(want["number"]))
            score.item(got, ok, f"{fname} p{want['page']} {want['number'] or ''} {want['title']}"
                       + (f" -> got number {got.get('number')}" if got and not ok else ""))
        score.extra += len(left)


def score_statements(key, statements, score):
    for fname, f in key.items():
        for want in f.get("statements", []):
            have = {norm(s.get("number")) for s in statements if s["file_name"] == fname and s["page"] == want["page"]
                    and norm(s.get("heading")) == norm(want["heading"])}
            for label in labels(want):
                score.item(norm(label) in have, True, f"{fname} p{want['page']} {want['heading']} {label}")


def main():
    key_path, project = sys.argv[1], sys.argv[2]
    api = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8002"
    key = yaml.safe_load(open(key_path, encoding="utf-8"))
    files = key["files"]
    print(f"{key['project']} (key status: {key.get('status')})")
    results = []
    docs = get(api, f"/projects/{project}/documents")
    if docs is None:
        print("  documents: endpoint not built")
    else:
        s_doc, s_part = Score("documents"), Score("parts")
        score_documents(files, docs, s_doc, s_part)
        s_sec = Score("sections")
        score_sections(files, docs, api, s_sec)
        results += [s_doc, s_part, s_sec]
    sheets = get(api, f"/projects/{project}/sheets")
    if sheets is None:
        print("  sheets: endpoint not built")
    else:
        results.append(Score("sheets"))
        score_sheets(files, sheets, results[-1])
    links = get(api, f"/projects/{project}/links")
    if links is None:
        print("  links: endpoint not built")
    else:
        s_ref, s_cite = Score("references"), Score("citations")
        score_links(files, links, "references", "reference", s_ref)
        score_links(files, links, "citations", "cites", s_cite)
        results += [s_ref, s_cite]
    statements = get(api, f"/projects/{project}/statements")
    if statements is None:
        print("  statements: endpoint not built")
    else:
        results.append(Score("statements"))
        score_statements(files, statements, results[-1])
    for s in results:
        print("  " + s.line())
    for s in results:
        for note in s.notes:
            print(f"    [{s.name}] {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
