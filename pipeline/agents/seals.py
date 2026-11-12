"""The `seals` agent: professional seals on the drawings, and PDF digital signatures (T0.7).

Seal checks are a port of the frontend's `lib/seals.ts` and the seal part of `lib/findings.ts`, with the same
groups, order and sentences. Seals come from the sheet read (`sheet.sources.read.seals`, each `{name, expiry,
license_number, box}`), the sheet's own date from its title block (`sources.read.title_block.date`). It reads only
stored data through `ctx`; signatures were read from the PDF during extraction and are `signature` regions.

Kinds, severity (the frontend's red is `issue`, yellow is `possible`) and fingerprint keys (upper-cased by
`fingerprint`; never ids, pages or boxes). `person` is the surname of the seal name, as the frontend groups people.
| kind                          | severity | keys                                              | when |
| seal.expired_when_signed      | issue    | person, expiry date (YYYY-MM-DD)                  | a seal expired before the date on a sheet it is on |
| seal.lapsed                   | possible | person, expiry date                               | expired since, but current when the sheets were dated |
| seal.missing                  | possible | sheet number (else sheet title, else file name and page) | a sheet has no seal where the title block says none, in a set where other sheets are sealed |
| seal.read_differs             | possible | person                                            | one person's seal is read differently (name or licence) on different sheets |
| seal.digital_signature        | info     | sheet number (else file name), signature field name | a PDF digital signature is on a page (signer and date as the signature states them) |
| seal.signature_changed_after  | possible | file name, field name of the last signature       | bytes follow the signed range of the file's last signature |

Signatures are read, not verified: valid or broken needs a cryptographic check that PyMuPDF does not offer.
Empty signature fields (not signed) make no finding.

"Today" is an input: `config["today"]` (ISO date), else the real date. Dates are compared by day, as the frontend
does (a seal is expired from the day after its expiry date).

Known gaps with the frontend (a date only the browser's `Date.parse` understands reads as unknown here): a month and
day with no year ("Dec 25", which the browser takes as 2001), and a date-time with a zone ("2027-05-31T00:00:00Z", which
the browser moves to local time). Neither is a date a seal shows."""
import re
from datetime import date, timedelta

from .base import Agent, Finding

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MONTH_NAMES = [m.capitalize() for m in MONTHS]


def _js_date(year, month, day):
    """`new Date(year, month - 1, day)`: a month or day out of range rolls over, years 0-99 mean 19xx."""
    if 0 <= year <= 99:
        year += 1900
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    try:
        return date(year, month, 1) + timedelta(days=day - 1)
    except (ValueError, OverflowError):
        return None


def _month(word):
    key = word[:3].upper()
    return MONTHS.index(key) + 1 if key in MONTHS else None


def parse_seal_date(text):
    """Seal dates are read off the drawing as printed ("5/31/2027", "3-31-21", "03/31/2026"). A date, or None."""
    if not text:
        return None
    s = text.strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m:
        return _js_date(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$", s)
    if m:
        year = 2000 + int(m[3]) if len(m[3]) == 2 else int(m[3])
        return _js_date(year, int(m[1]), int(m[2]))
    # What the browser's Date.parse also understands, for the forms that turn up: "May 31, 2027", "31 May 2027",
    # "May 2027" (the 1st), "2027/5/31", "2027-05-31T00:00:00".
    m = re.match(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$", s)
    if m and _month(m[1]):
        return _js_date(int(m[3]), _month(m[1]), int(m[2]))
    m = re.match(r"^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$", s)
    if m and _month(m[2]):
        return _js_date(int(m[3]), _month(m[2]), int(m[1]))
    m = re.match(r"^([A-Za-z]{3,9})\.?,?\s+(\d{4})$", s)
    if m and _month(m[1]):
        return _js_date(int(m[2]), _month(m[1]), 1)
    m = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?:[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?$", s)   # a time with no zone is local time
    if m:
        return _js_date(int(m[1]), int(m[2]), int(m[3]))
    return None


def seal_state(seal, today):
    """expired | valid | unknown. A seal is valid through its expiry day."""
    expiry = parse_seal_date(seal.get("expiry"))
    if not expiry:
        return "unknown"
    return "expired" if expiry < today else "valid"


def seals_of(sheet):
    return ((sheet.get("sources") or {}).get("read") or {}).get("seals") or []


def title_block(sheet):
    return ((sheet.get("sources") or {}).get("read") or {}).get("title_block") or {}


def sheet_date(sheet):
    """The date printed in the title block ("JUNE 1 2026", "04/27/23", "DECEMBER 2019"), or None."""
    raw = title_block(sheet).get("date")
    if not isinstance(raw, str) or not raw.strip():
        return None
    m = re.search(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.?\s+(?:(\d{1,2}),?\s+)?(\d{4})\b", raw.upper())
    if m:
        return _js_date(int(m[3]), MONTHS.index(m[1]) + 1, int(m[2]) if m[2] else 1)
    return parse_seal_date(raw)


def seal_person(seal):
    """Seals of one person share a surname; the readings of the rest of the stamp may differ between sheets."""
    words = re.sub(r"[^A-Z ]", " ", (seal.get("name") or "").upper()).strip().split()
    return words[-1] if words else ""


def seal_who(seal):
    """'Lynne Dwyer, licence 3607'"""
    name = seal.get("name")
    name = re.sub(r"(^|[\s.])([a-z])", lambda m: m[1] + m[2].upper(), name.lower()) if name else "A seal"
    licence = seal.get("license_number")
    return ", ".join(p for p in [name, licence and f"licence {licence}"] if p)


def fmt_day(day):
    """'May 31, 2027'"""
    return f"{MONTH_NAMES[day.month - 1]} {day.day}, {day.year}"


def most_common(values):
    """The value seen most often; the first seen wins a tie."""
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    best = None
    for v, n in counts.items():
        if best is None or n > counts[best]:
            best = v
    return best


def _reading(seal):
    return ", ".join(p for p in [seal.get("name"), seal.get("license_number")] if p)


class SealsAgent(Agent):
    id = "seals"
    version = "1"
    discipline = "structural"
    config_schema = {"type": "object", "properties": {"today": {"type": "string", "format": "date",
                     "description": "The date seals are judged against. Default: the real date."}}}

    def run(self, ctx, config):
        today = config.get("today") or date.today()
        today = date.fromisoformat(today) if isinstance(today, str) else today
        sheets = ctx.sheets()
        region_box = {}
        for r in ctx.regions(kind="seal"):
            region_box.setdefault(r["page_id"], r["box"])
        title_box = {}
        for r in ctx.regions(kind="title_block"):
            title_box.setdefault(r["page_id"], r["box"])

        def place(s):
            return s["number"] if s["number"] is not None else f"p. {s['page']}"

        def where(s):
            return f"{s['number'] if s['number'] else s['file_name']} · p. {s['page']}"

        def evidence(s, i):
            seal = seals_of(s)[i]
            quote = ", ".join(p for p in [_reading(seal), seal.get("expiry") and f"expires {seal['expiry']}"] if p)
            return {"document_id": s["document_id"], "page_id": s["page_id"], "box": seal.get("box") or region_box.get(s["page_id"]),
                    "quote": quote, "source": "image", "role": "drawing"}

        out = []

        # Expired seals, one finding per person and expiry date: judged against the sheet's own date when it has one.
        expired = {}
        for s in sheets:
            signed = sheet_date(s)
            for i, seal in enumerate(seals_of(s)):
                if seal_state(seal, today) != "expired":
                    continue
                end = parse_seal_date(seal.get("expiry"))
                hit = {"sheet": s, "i": i, "seal": seal, "before": bool(signed) and end < signed}
                expired.setdefault((seal_person(seal), end), []).append(hit)
        for (person, end), hits in expired.items():
            before = [h for h in hits if h["before"]]
            first = (before or hits)[0]
            who = seal_who({**first["seal"], "name": most_common([h["seal"].get("name") or "" for h in hits]) or None,
                            "license_number": most_common([h["seal"].get("license_number") or "" for h in hits]) or None})
            on = [place(h["sheet"]) for h in hits]
            day = fmt_day(end)
            if before:
                sentence = f"{who}: the seal expired {day}, before the date on {', '.join(place(h['sheet']) for h in before)}."
            else:
                on_text = f"sheet {on[0]}" if len(on) == 1 else f"{len(on)} sheets ({', '.join(on)})"
                sentence = (f"{who}: the seal shows expiry {day} on {on_text}. The sheets are dated before that, "
                            "so it was current when signed; it has lapsed since.")
            out.append(Finding(
                kind="seal.expired_when_signed" if before else "seal.lapsed", severity="issue" if before else "possible",
                sentence=sentence, keys=[person, end.isoformat()],
                evidence=[evidence(first["sheet"], first["i"]), *[evidence(h["sheet"], h["i"]) for h in hits if h is not first]],
                info={"status": "Expired when signed" if before else "Seal has lapsed",
                      "sub": "Check the renewal date in the seal, and whether the set needs a current seal.",
                      "where": where(first["sheet"]), "person": person, "expiry": end.isoformat(), "sheets": on}))

        # A sheet with no seal, in a set whose other sheets are sealed. (The sheets list says a page has a seal region
        # or nothing, never "no seal", so only the title block's own "seal: false" counts.)
        if any(seals_of(s) for s in sheets):
            for s in sheets:
                if seals_of(s) or title_block(s).get("seal") is not False:
                    continue
                named = f"sheet {s['number']}" if s["number"] else f"p. {s['page']}"
                out.append(Finding(
                    kind="seal.missing", severity="possible",
                    sentence=f"No engineer's or architect's seal was found on {named}.",
                    keys=[s["number"] or s["title"] or f"{s['file_name']} {s['page']}"],
                    evidence=[{"document_id": s["document_id"], "page_id": s["page_id"], "box": title_box.get(s["page_id"]),
                               "quote": "No seal found", "source": "image", "role": "drawing"}],
                    info={"status": "No seal found", "sub": "Other sheets in the set are sealed. Check the title block by eye.",
                          "where": where(s)}))

        # One person's seal read differently on different sheets: the name or licence is unsure, so say so.
        people = {}
        for s in sheets:
            for i, seal in enumerate(seals_of(s)):
                k = seal_person(seal)
                if k:
                    people.setdefault(k, []).append({"sheet": s, "i": i, "seal": seal})
        for k, hits in people.items():
            def reading(h):
                return re.sub(r"\s+", " ", _reading(h["seal"]).upper())
            variants = list(dict.fromkeys(reading(h) for h in hits))
            if len(variants) < 2:
                continue
            listed = "; ".join(f"{v} ({', '.join(place(h['sheet']) for h in hits if reading(h) == v)})" for v in variants)
            out.append(Finding(
                kind="seal.read_differs", severity="possible", sentence=f"The seal is read differently on different sheets: {listed}.",
                keys=[k], evidence=[evidence(h["sheet"], h["i"]) for h in hits],
                info={"status": "Seal read differs", "sub": "Either the stamps differ or the reading is unsure. Compare the seals by eye.",
                      "where": where(hits[0]["sheet"]), "person": k, "readings": variants}))

        out += self._signatures(ctx, sheets)
        return out

    def _signatures(self, ctx, sheets):
        """PDF digital signatures, from the `signature` regions that extraction made (step pages)."""
        number_of = {s["page_id"]: s["number"] for s in sheets if s["number"]}
        document_of = {p["id"]: p["document_id"] for p in ctx.pages()}
        found = [r for r in ctx.regions(kind="signature") if r["info"].get("signed")]
        out, by_file = [], {}
        for r in found:
            info = r["info"]
            number = number_of.get(r["page_id"])
            place = f"Sheet {number}" if number else f"{r['file_name']}, p. {r['page']}"
            ev = {"document_id": document_of.get(r["page_id"]), "page_id": r["page_id"], "box": r["box"],
                  "quote": info.get("signer") or info.get("field_name") or "digital signature", "source": "pdf", "role": "drawing"}
            day = info.get("date") and date.fromisoformat(info["date"][:10])
            by = f" by {info['signer']}" if info.get("signer") else ""
            when = f" on {fmt_day(day)}" if day else ""
            out.append(Finding(
                kind="seal.digital_signature", severity="info",
                sentence=f"{place} carries a digital signature{by}{when}. The signature was read, not checked.",
                keys=[number or r["file_name"], info.get("field_name") or ""], evidence=[ev],
                info={"signer": info.get("signer"), "date": info.get("date"), "reason": info.get("reason"),
                      "location": info.get("location"), "format": info.get("format"), "checked": False}))
            by_file.setdefault(r["file_name"], []).append((r, ev, place))
        for file_name, signatures in by_file.items():
            last, ev, place = signatures[-1]
            covered = max((r["info"].get("covered_to") or 0) for r, _, _ in signatures)
            size = last["info"].get("file_size") or 0
            if covered and size and covered < size:
                out.append(Finding(
                    kind="seal.signature_changed_after", severity="possible",
                    sentence=f"{file_name} has bytes after its last digital signature ({place}), so it was changed after it was signed.",
                    keys=[file_name, last["info"].get("field_name") or ""], evidence=[ev],
                    info={"covered_to": covered, "file_size": size}))
        return out
