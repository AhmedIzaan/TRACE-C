"""Step 4: structure of a report, read from the stored page text (step 1) and its parts (step 2).

- Sections: headings in the body. A heading is a short line set apart from the body text (bold or
  larger than the body size), not a sentence, not a caption; its number (1, 2.1, C, IV) is printed
  in front of it, on the same line or just left of it. Level comes from the number, else from style.
- Citations: entries of a references list (a section whose title is a references word) matched to
  the other reports of the project, by date, then report number (same rules as drawing citations).

Pure functions on page dicts; wording in data/reports.yaml.
"""
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import yaml

from .doctype import clean, lines
from .sheet_structure import norm
from .sheet_structure import citations as match_citations

DATA = Path(__file__).parent / "data" / "reports.yaml"
NUMBER = re.compile(r"^(?P<n>\d{1,2}(?:\.\d{1,2}){0,3}|[A-Z]|[IVX]{1,4})(?:[.):]|\s)\s*(?P<t>.*)$")
MAX_WORDS = 12        # a heading is at most this many words
SIZE_UP = 1.08        # ...or this much larger than the body text when not bold
MONTH_DAY = (r"(?i)\b(?:january|february|march|april|may|june|july|august|september|october|november|december)"
             r"\s+\d{1,2}\b(?!,?\s*\d{4})")
RUNNING_PAGES = 3     # text at one height on this many pages is a running header


@lru_cache(maxsize=1)
def vocab():
    v = yaml.safe_load(DATA.read_text(encoding="utf-8"))
    v["caption_re"] = re.compile(v["captions"], re.I)
    v["references_re"] = re.compile(v["references_titles"], re.I)
    return v


def _margin(page, line):
    m = vocab()["margin_share"]
    y = (line["box"][1] + line["box"][3]) / 2 / page["height"]
    return y < m or y > 1 - m


def _body_style(pages):
    """The size and font most characters of the body are set in."""
    size, font = Counter(), Counter()
    for p in pages:
        for l in lines(p):
            n = len(l["text"])
            size[round(l["size"], 1)] += n
            font[(l.get("font"), bool(l.get("bold")))] += n
    return (size.most_common(1)[0][0] if size else 10), (font.most_common(1)[0][0] if font else (None, False))


def _number_only(text):
    """A line that is only a section number (1, 2.1, C): printed apart from its title."""
    m = NUMBER.match(clean(text) + " x")
    return bool(m) and not m.group("t").strip(" x")


def _heading_text(t):
    v = vocab()
    words = t.split()
    return (0 < len(words) <= MAX_WORDS and not t.endswith((".", ",", ";")) and not v["caption_re"].match(t)
            and re.search(r"[A-Za-z]{3}", t) and not re.match(r"^(?:page\s+)?\d+$", t, re.I)
            and not re.search(r"\.{4,}|\s\d{1,3}$", t))   # contents lines end in dot leaders or page numbers


def sections(pages, parts):
    """[{number, title, level, page, box, last_page}] for the body part (or all pages when no parts)."""
    body = next((p for p in parts if p["kind"] == "body"), None)
    in_body = [p for p in pages if not body or body["first_page"] <= p["number"] <= body["last_page"]]
    size, (font, bold) = _body_style(in_body)
    # Running headers: the same text at the same height on several pages.
    seen = Counter((norm(l["text"]), round(l["box"][1] / 10)) for p in pages for l in lines(p))
    running = {k for k, n in seen.items() if n >= RUNNING_PAGES}
    cover = {norm(l["text"]) for l in lines(pages[0]) if len(l["text"].split()) >= 3} if pages else set()   # the report title repeated
    found = []
    for p in in_body:
        ls = [l for l in lines(p) if tuple(l.get("dir") or [1, 0]) == (1, 0) and not _margin(p, l)
              and (norm(l["text"]), round(l["box"][1] / 10)) not in running]
        ls.sort(key=lambda l: (round(l["box"][1]), l["box"][0]))
        x_left = min((l["box"][0] for l in ls), default=0)
        used = set()
        for i, l in enumerate(ls):
            if id(l) in used:
                continue
            t = clean(l["text"])
            row = [o for o in ls if o is not l and abs(o["box"][1] - l["box"][1]) <= 0.5 * l["size"]
                   and not _number_only(o["text"])]
            if row or (norm(t) in cover and p is not pages[0]):   # a table cell or run-in word; the title again
                continue
            nxt_row = min((o for o in ls if o["box"][1] >= l["box"][3] - 1), key=lambda o: o["box"][1], default=None)
            if nxt_row and sum(abs(o["box"][1] - nxt_row["box"][1]) <= 0.5 * o["size"]
                              and not _number_only(o["text"]) for o in ls) >= 2:
                continue     # the title of a table: the next row has several cells
            strong = (l.get("bold") and not bold) or l["size"] >= size * SIZE_UP
            if not strong:   # a plain heading: alone at the left margin, space above, a paragraph below
                above = [o for o in ls if o["box"][3] <= l["box"][1] + 1]
                below = [o for o in ls if o["box"][1] >= l["box"][3] - 1]
                gap_up = l["box"][1] - max((o["box"][3] for o in above), default=0)
                nxt = min(below, key=lambda o: o["box"][1], default=None)
                if not (abs(l["box"][0] - x_left) <= l["size"] and t[:1].isupper() and gap_up >= 1.2 * l["size"]
                        and nxt and 0.3 * l["size"] <= nxt["box"][1] - l["box"][3] <= 2.5 * l["size"]
                        and len(t.split()) <= 8 and len(clean(nxt["text"]).split()) > len(t.split()) + 3):
                    continue
            number = None
            m = NUMBER.match(t)
            if m and m.group("t") and (m.group("n")[0].isdigit() or len(m.group("n")) == 1 or m.group("t")[:1].isupper()):
                number, t = m.group("n"), m.group("t")
            else:  # a number printed apart, just left on the same row
                left = [o for o in ls if o is not l and abs(o["box"][1] - l["box"][1]) <= 0.5 * l["size"]
                        and o["box"][2] <= l["box"][0] and l["box"][0] - o["box"][2] < 6 * l["size"]
                        and _number_only(o["text"])]
                if left:
                    number = NUMBER.match(clean(left[-1]["text"]) + " x").group("n")
            # A title running onto a second line in the same style.
            nxt = [o for o in ls if o is not l and 0 <= o["box"][1] - l["box"][3] <= 0.6 * l["size"]
                   and abs(o["box"][0] - l["box"][0]) <= 2 * l["size"] and abs(o["size"] - l["size"]) < 0.5
                   and bool(o.get("bold")) == bool(l.get("bold"))]
            if nxt and not t.endswith(":") and _heading_text(t + " " + clean(nxt[0]["text"])):
                used.add(id(nxt[0]))
                t = t + " " + clean(nxt[0]["text"])
            t = t.rstrip(":").strip()
            if not _heading_text(t):
                continue
            found.append({"number": number, "title": t, "page": p["number"], "box": list(l["box"]),
                          "size": l["size"], "caps": t == t.upper()})
    # Level: from the number when there is one, else by style rank (bigger, then capitals, first).
    styles = sorted({(-round(s["size"]), not s["caps"]) for s in found})
    for s in found:
        n = s["number"]
        s["level"] = n.count(".") + 1 if n and n[0].isdigit() else styles.index((-round(s["size"]), not s["caps"])) + 1
    last = (body or {}).get("last_page") or (pages[-1]["number"] if pages else 0)
    for a, b in zip(found, found[1:] + [None]):
        a["last_page"] = b["page"] if b else last
        a.pop("size"), a.pop("caps")
    return found


def reference_entries(pages, secs):
    """Entries of the references list: [{page, text, box}] (one per hanging-indent paragraph)."""
    v, out = vocab(), []
    for i, s in enumerate(secs):
        if not v["references_re"].match(s["title"]):
            continue
        end = secs[i + 1] if i + 1 < len(secs) else None
        for p in pages:
            if not s["page"] <= p["number"] <= (end["page"] if end else s["last_page"]):
                continue
            ls = sorted((l for l in lines(p) if not _margin(p, l)), key=lambda l: (round(l["box"][1]), l["box"][0]))
            ls = [l for l in ls if (p["number"] > s["page"] or l["box"][1] > s["box"][3])
                  and (not end or p["number"] < end["page"] or l["box"][3] < end["box"][1])]
            if not ls:
                continue
            x0 = min(l["box"][0] for l in ls)
            cur = None
            for l in ls:
                starts = l["box"][0] <= x0 + 0.8 * l["size"]
                gap = cur and l["box"][1] - cur["box"][3] > 0.9 * l["size"]
                if cur is None or (starts and gap) or (starts and cur["indented"]):
                    cur = {"page": p["number"], "text": clean(l["text"]), "box": list(l["box"]), "indented": False}
                    out.append(cur)
                else:
                    cur["text"] += " " + clean(l["text"])
                    cur["indented"] = cur["indented"] or not starts
                    b = cur["box"]
                    cur["box"] = [min(b[0], l["box"][0]), b[1], max(b[2], l["box"][2]), l["box"][3]]
    for e in out:
        e.pop("indented")
    return out


def citations(pages, secs, reports):
    """Reference-list entries that cite another report of the project: [{page, text, box, target, to_report, resolved}].
    reports: the project's other reports [{key, firm, date, number, kind}]."""
    entries = [e for e in reference_entries(pages, secs)
               if re.search(vocab()["report_entry"], e["text"], re.I)]
    for e in entries:   # author-year entries ("Firm, 2016, Title, October 11."): the day takes the entry's year
        year = re.search(r"\b((?:19|20)\d{2})[a-z]?\b", e["text"], re.I)
        if year:
            e["text"] = re.sub(MONTH_DAY, lambda m: f"{m.group(0)}, {year.group(1)}", e["text"])
    return match_citations(entries, reports)
