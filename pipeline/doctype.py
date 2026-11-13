"""Step 2: which pages of a file form which document, and the parts of each report.

Works on stored page data (step 1 output), so it runs without re-reading the PDF. A page is
{"number", "width", "height", "blocks": [{"source", "lines": [{"text", "box", "size", "bold"}]}]}.

How it decides (vocabulary in data/doctypes.yaml, no sample knowledge):
1. Drawing sheets vs. document pages by paper size. Each run of drawing sheets is a drawing set;
   each run of document pages is a report (or letter).
2. In a report, the body is the run of pages whose printed page number (header/footer) differs
   from the PDF page by one constant offset. Pages before it are front matter (title page, letter,
   contents). Appendix covers are lines standing alone such as "APPENDIX B"; pages between the body
   and the first appendix are figures (or "back" when nothing marks them as figures).
3. Title, firm, date and number come from the first pages and the running headers.
Nothing is guessed: where a rule finds nothing, the field is null and a flag says why.
"""
import re
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]
WORD_DATE = re.compile(r"\b(" + "|".join(m[:3] for m in MONTHS) + r")[a-z]*\.?\s+(\d{1,2})\s*,?\s*(\d{4})\b", re.I)
NUM_DATE = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})\b")
MAX_BODY_GAP = 3   # unnumbered pages (scans, full-page tables) allowed inside the body run


@lru_cache
def vocab():
    data = yaml.safe_load((Path(__file__).parent / "data" / "doctypes.yaml").read_text(encoding="utf-8"))
    flags = re.I
    return {
        **data,
        "appendix_re": re.compile(data["appendix"], flags),
        "figures_re": re.compile(data["figures"], flags),
        "contents_re": re.compile(data["contents"], flags),
        "page_number_re": re.compile(data["page_number"], flags),
        "report_re": re.compile(r"\b(" + "|".join(data["report_words"]) + r")\b", flags),
        "number_res": [re.compile(r"\b" + label + data["number_value"], flags) for label in data["number_labels"]],
        "firm_re": re.compile(r"(\b(" + "|".join(data["firm_words"]) + r")\b|[\s,](" + "|".join(data["firm_endings"]) + r")\s*$)", flags),
        "firm_cue_re": re.compile(r"\b(" + "|".join(data["firm_cues"]) + r")\b", flags),
        "client_re":re.compile(r"^\s*(" + "|".join(data["client_cues"]) + r")\b[:\s]*(?P<rest>.*)$", flags),
    }


def lines(page):
    return [line for block in page["blocks"] for line in block["lines"]]


def clean(text):
    return " ".join(str(text).split())


def is_drawing(page):
    return min(page["width"], page["height"]) / 72 >= vocab()["drawing_min_short_side_in"]


def margin_lines(page):
    zone = vocab()["margin_share"] * page["height"]
    return [l for l in lines(page) if l["box"][3] <= zone or l["box"][1] >= page["height"] - zone]


def iso_dates(text):
    found = []
    for m in WORD_DATE.finditer(text):
        month = [x[:3] for x in MONTHS].index(m.group(1).lower()[:3]) + 1
        found.append((int(m.group(3)), month, int(m.group(2))))
    for m in NUM_DATE.finditer(text):
        year = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        found.append((year, int(m.group(1)), int(m.group(2))))
    out = []
    for y, mo, d in found:
        try:
            out.append(date(y, mo, d).isoformat())
        except ValueError:
            pass
    return out


def printed_number(page):
    """The page's printed page number from a header/footer line standing alone, or None."""
    for line in margin_lines(page):
        m = vocab()["page_number_re"].match(clean(line["text"]))
        if m:
            return int(m.group("n"))
    return None


def standalone(page, pattern):
    """(line, match) for lines of the page that match a part pattern on their own."""
    return [(l, m) for l in lines(page) if (m := pattern.match(clean(l["text"])))]


def body_run(pages):
    """(first, last, offset) of the main numbered run, or None. PDF page = printed page + offset."""
    numbered = {p["number"]: printed_number(p) for p in pages}
    votes = Counter(n - v for n, v in numbered.items() if v is not None)
    if not votes:
        return None
    offset, count = votes.most_common(1)[0]
    if count < 2:
        return None
    hits = sorted(n for n, v in numbered.items() if v is not None and n - v == offset)
    # Longest stretch of hits with small gaps.
    best, run = [], [hits[0]]
    for n in hits[1:]:
        if n - run[-1] <= MAX_BODY_GAP + 1:
            run.append(n)
        else:
            best, run = max(best, run, key=len), [n]
    best = max(best, run, key=len)
    first = max(pages[0]["number"], min(best[0], offset + 1))  # printed page 1 is often unnumbered
    return first, best[-1], offset


def appendix_starts(pages, body):
    """[(page number, label, title)] in order, one per label, outside the body and contents."""
    v, starts, seen = vocab(), [], set()
    for page in pages:
        if body and body[0] <= page["number"] <= body[1]:
            continue
        if standalone(page, v["contents_re"]):
            continue
        sizes = sorted(l["size"] for l in lines(page)) or [0]
        median = sizes[len(sizes) // 2]
        for line, m in standalone(page, v["appendix_re"]):
            label = m.group("label").upper()
            # A cover names its appendix prominently or on a page with little else.
            prominent = line["size"] >= median * 1.15 or len(lines(page)) <= 25
            if label not in seen and prominent:
                title = clean(m.group("title")) or cover_title(page, line)
                starts.append((page["number"], label, title or None))
                seen.add(label)
                break
    return starts


def cover_title(page, label_line):
    """The text right under an appendix label on its cover page."""
    below = sorted((l for l in lines(page) if l["box"][1] > label_line["box"][1] and l is not label_line
                    and not vocab()["appendix_re"].match(clean(l["text"]))), key=lambda l: l["box"][1])
    below = [l for l in below if l["box"][1] - label_line["box"][3] < 6 * label_line["size"]]
    return clean(" ".join(l["text"] for l in below[:3])) if below else None


def parts_of(pages, flags):
    first, last = pages[0]["number"], pages[-1]["number"]
    body = body_run(pages)
    if body is None:
        flags.append("no printed page numbers found; body taken as everything before the first appendix")
    apps = appendix_starts(pages, body)
    app_first = apps[0][0] if apps else last + 1
    if body is None:
        body = (first, app_first - 1, None)
    elif body[1] >= app_first:
        body = (body[0], app_first - 1, body[2])
    parts = []
    if body[0] > first:
        parts.append({"kind": "front", "first_page": first, "last_page": body[0] - 1})
    parts.append({"kind": "body", "first_page": body[0], "last_page": body[1]})
    if body[1] + 1 < app_first:
        between = [p for p in pages if body[1] < p["number"] < app_first]
        figure_like = any(standalone(p, vocab()["figures_re"]) or any(
            re.search(r"\b(figure|plate)\s+[A-Z0-9IVX]+\b", l["text"], re.I) for l in lines(p)) for p in between)
        parts.append({"kind": "figures" if figure_like else "back", "first_page": body[1] + 1, "last_page": app_first - 1})
    for n, (start, label, title) in enumerate(apps):
        end = apps[n + 1][0] - 1 if n + 1 < len(apps) else last
        parts.append({"kind": "appendix", "label": label, "title": title, "first_page": start, "last_page": end})
    return parts, body[2]


def most_common(items):
    return Counter(items).most_common(1)[0][0] if items else None


def report_title(pages):
    """Largest lines naming a kind of document on the first pages (title page or letter subject)."""
    v = vocab()
    for page in pages[:3]:
        cands = [l for l in lines(page) if v["report_re"].search(l["text"]) and len(clean(l["text"])) > 8
                 and not v["contents_re"].match(clean(l["text"]))]
        if not cands:
            continue
        top = max(l["size"] for l in cands)
        best = min((l for l in cands if l["size"] >= top * 0.95), key=lambda l: l["box"][1])
        same = sorted((l for l in lines(page) if abs(l["size"] - best["size"]) < 0.5), key=lambda l: (l["box"][1], l["box"][0]))
        # Lines above in the same title (a title page's first line may lack the report word)...
        group, i = [best], same.index(best)
        for l in reversed(same[:i]):
            if group[0]["box"][1] - l["box"][3] > 1.2 * best["size"] or v["client_re"].match(clean(l["text"])) \
                    or l["text"].rstrip().endswith(":"):
                break
            group.insert(0, l)
        # ...and the lines that continue it, while the spacing stays that of one title.
        for l in same[i + 1:]:
            if l["box"][1] - group[-1]["box"][3] > 1.2 * best["size"] or re.search(r"\d{3}", l["text"]):
                break   # a gap, or an address / number line under the title
            group.append(l)
        text = clean(" ".join(l["text"] for l in group))
        return re.sub(r"^(subject|re)\s*:\s*", "", text, flags=re.I)
    return None


def doc_number(pages):
    """(chosen number, {label: number}) from the first pages and running headers."""
    found = {}
    text = "\n".join(clean(l["text"]) for p in pages[:6] for l in lines(p))
    for label, pattern in zip(vocab()["number_labels"], vocab()["number_res"]):
        values = [m.group("v").rstrip(".") for m in pattern.finditer(text)]
        values = [x for x in values if re.search(r"\d", x)]
        if values:
            found[label] = most_common(values)
    return (next(iter(found.values())) if found else None), found


def is_org(text):
    v = vocab()
    return 3 < len(text) < 60 and bool(v["firm_re"].search(text)) and not v["report_re"].search(text) \
        and not re.search(r"\d{3}", text)


def firm_name(pages, client=None):
    """The organisation that signs the report ("Respectfully submitted, <firm>"); failing that, the
    organisation line seen most often that is not the client (reports often print the client in
    every running header)."""
    v = vocab()
    for page in pages:
        ls = sorted(lines(page), key=lambda l: (l["box"][1], l["box"][0]))
        for n, line in enumerate(ls):
            if v["firm_cue_re"].search(line["text"]):
                for nxt in ls[n + 1:n + 5]:
                    t = clean(nxt["text"]).strip(",")
                    if is_org(t) and (not client or client.upper() not in t.upper()):
                        return t
    counts = Counter(clean(l["text"]).strip(",") for p in pages for l in lines(p))
    ranked = [t for t, _ in counts.most_common() if is_org(t) and (not client or client.upper() not in t.upper())]
    return ranked[0] if ranked else None


def client_name(pages):
    for page in pages[:3]:
        ls = sorted(lines(page), key=lambda l: (l["box"][1], l["box"][0]))
        for n, line in enumerate(ls):
            m = vocab()["client_re"].match(clean(line["text"]))
            if m:
                rest = clean(m.group("rest"))
                if rest:
                    return rest
                if n + 1 < len(ls):
                    return clean(ls[n + 1]["text"])
    return None


def report_date(pages, body_first):
    heads = [d for p in pages if p["number"] >= body_first for l in margin_lines(p) for d in iso_dates(l["text"])]
    if heads:
        return most_common(heads)
    for page in pages[:3]:
        for line in sorted(lines(page), key=lambda l: l["box"][1]):
            ds = iso_dates(line["text"])
            if ds:
                return ds[0]
    return None


def drawing_title(pages):
    """Project name: the largest text repeated on most sheets of the set (title-block project cell)."""
    if len(pages) < 2:
        return None
    seen = Counter()
    for page in pages:
        seen.update({clean(l["text"]).upper() for l in lines(page) if len(clean(l["text"])) > 3})
    repeated = {t for t, c in seen.items() if c >= 0.6 * len(pages) and not re.search(r"\d", t)}
    if not repeated:
        return None
    # Judge on a typical sheet (the cover is often laid out differently).
    page = max(pages[len(pages) // 4: 3 * len(pages) // 4] or pages,
               key=lambda p: sum(clean(l["text"]).upper() in repeated for l in lines(p)))
    cands = [l for l in lines(page) if clean(l["text"]).upper() in repeated]
    if not cands:
        return None
    top = max(cands, key=lambda l: l["size"])
    group = [l for l in cands if abs(l["size"] - top["size"]) < 0.5 and abs(l["box"][0] - top["box"][0]) < 4 * top["size"]
             and abs(l["box"][1] - top["box"][1]) < 4 * top["size"]]
    group.sort(key=lambda l: l["box"][1])
    return clean(" ".join(l["text"] for l in group))


def runs(pages):
    out = []
    for page in pages:
        kind = "drawing_set" if is_drawing(page) else "report"
        if out and out[-1][0] == kind:
            out[-1][1].append(page)
        else:
            out.append((kind, [page]))
    return out


def documents(pages, slot=None):
    """Documents in one file, in page order. `slot` is where the applicant uploaded it, as the application's slot (`{label, kind}`,
    kind `drawings`, `report` or `other`; `app/slots.py`), or None when unknown."""
    slot_kind = (slot or {}).get("kind")
    pages = sorted(pages, key=lambda p: p["number"])
    found = []
    for kind, group in runs(pages):
        flags, doc = [], {"kind": kind, "first_page": group[0]["number"], "last_page": group[-1]["number"]}
        if kind == "drawing_set":
            doc.update(title=drawing_title(group), firm=None, date=None, number=None, info={"parts": []})
            if slot_kind == "report":
                flags.append(f"drawing sheets in the '{slot['label']}' slot")
        else:
            parts, offset = parts_of(group, flags)
            body_first = next(p["first_page"] for p in parts if p["kind"] == "body")
            number, numbers = doc_number(group)
            client = client_name(group)
            doc.update(title=report_title(group), firm=firm_name(group, client), date=report_date(group, body_first),
                       number=number, info={"parts": parts, "page_offset": offset, "numbers": numbers,
                                            "client": client})
            if slot_kind == "drawings":
                flags.append(f"document pages (not drawing size) in the '{slot['label']}' slot")
        for field in ("title", "date") if kind == "report" else ("title",):
            if not doc.get(field):
                flags.append(f"{field} not found")
        doc["flags"] = flags
        found.append(doc)
    return found
