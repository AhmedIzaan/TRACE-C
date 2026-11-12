"""PROTOTYPE (Oaks method trials, see docs/archive/AUDIT_STEP0.md): contains sample-fitted rules. Platform code must not import this.

Split a combined geotechnical PDF into its reports, and read each report's own reference list.

A report starts at its opening letter (a date near the top, with Attention/Subject/Dear/Project No).
Body pages repeat the report title and date in a running header, so they are not starts.
"""
import re
from datetime import datetime
from difflib import get_close_matches

MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
MONTHS = MONTH.strip("(?:)").split("|")
DATE = rf"{MONTH}\s+\d{{1,2}},\s*\d{{4}}"
HEADER = re.compile(rf"Project No\.\s*(\S+)\s+(.+?)\s+({DATE})")


def norm(page):
    return " ".join(page.get_text().split())


def iso(text):
    return datetime.strptime(" ".join(text.replace(",", ", ").split()), "%B %d, %Y").date().isoformat()


def letter_date(text):
    """Date in a report's opening letter, near the top of the page, before any body text."""
    match = re.search(DATE, text[:220])
    if match and re.search(r"\b(Attention|Subject|Dear|Project No)", text, re.I):
        return iso(match.group())
    return None


def is_running_page(text):
    """Body pages repeat the report title and date in a header, so they aren't opening letters."""
    return bool(re.match(r"^[A-Z& ]+ Project No\.", text))


def from_text(doc):
    """[(first page, date)], pages counted from 1."""
    starts = []
    for i, page in enumerate(doc):
        text = norm(page)
        if is_running_page(text):
            continue
        date = letter_date(text)
        if not date:
            continue
        start = i + 1
        previous = norm(doc[i - 1]) if i else ""
        if i and len(previous) < 700 and "GEOTECHNICAL" in previous.upper():
            start = i  # A short title page immediately before the letter belongs to this report.
        starts.append((start, date))
    return starts


def from_bookmarks(doc):
    starts = []
    for level, _title, page in doc.get_toc():
        if level != 1:
            continue
        date = None
        for number in (page, page + 1):
            date = letter_date(norm(doc[number - 1]))
            if date:
                break
        starts.append((page, date))
    return starts


def citations(doc, first=1, last=None):
    """Reference entries: 2019b, "Title", Project No. X, dated October 22 -> {"2019b": (date, page, title)}.

    The year comes from the citation key, and month names may contain typos (Setpember).
    """
    entry = re.compile(r"\b(\d{4}[a-z]?),\s*[“\"](.{5,300}?)[”\"].{0,120}?dated\s+([A-Za-z]+)\.?\s+(\d{1,2})\b")
    found = {}
    for number in range(first, (last or len(doc)) + 1):
        for key, title, month, day in entry.findall(norm(doc[number - 1])):
            close = get_close_matches(month.capitalize(), MONTHS, n=1, cutoff=0.7)
            if close:
                found.setdefault(key, (iso(f"{close[0]} {day}, {key[:4]}"), number, " ".join(title.split())))
    return found


def cited_reports(doc):
    """{date: (page, title)} for every reference entry in the whole PDF (Test 1)."""
    return {date: (page, title[:60]) for date, page, title in citations(doc).values()}


def reports(doc):
    """Each report: id (its date), pages, title and project number from its running header, own citations."""
    starts = from_text(doc)
    found = []
    for n, (start, date) in enumerate(starts):
        end = starts[n + 1][0] - 1 if n + 1 < len(starts) else len(doc)
        header = next((HEADER.search(norm(doc[p - 1])[:300]) for p in range(start, end + 1)
                       if is_running_page(norm(doc[p - 1])) and HEADER.search(norm(doc[p - 1])[:300])), None)
        found.append({
            "id": date, "date": date, "first_page": start, "last_page": end,
            "title": header[2] if header else None, "project_no": header[1] if header else None,
            "citations": {k: {"date": d, "page": p, "title": t} for k, (d, p, t) in citations(doc, start, end).items()},
        })
    return found
