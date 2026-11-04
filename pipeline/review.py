"""One findings list for the reviewer: every check run, each finding with pictures of where it is.

Runs from the on-disk Gemini cache only (no new calls). Writes one self-contained HTML page: problems
first, then items to review, then the checks that passed. The reviewer marks each finding agree /
not a problem / unsure with a note; decisions stay in the browser and can be downloaded as JSON.
"""
import base64
import html
import json
from collections import Counter, defaultdict
from datetime import date

import pymupdf

from . import checks, facts, footings, seals, title_block
from .gemini import Gemini
from .geometry import crop, from_box_2d, to_display
from .phrases import read_phrases
from .references import callouts, detail_marks, resolve
from .reports import reports
from .sheets import identify, plain
from .tables import read_rows, table_at

MAX_PX = 900


# ---------- places and pictures ----------

def place(doc_name, page, box, caption, mark=None):
    if box is None:
        return None
    return {"doc": doc_name, "page": page.number + 1, "box": pymupdf.Rect(box), "caption": caption,
            "mark": pymupdf.Rect(mark) if mark else None}


def report_spot(page, text, caption, above=50, below=200):
    """A full-width band of a report page around some text, with the text marked."""
    hits = page.search_for(text)
    if not hits:
        return None
    hit = to_display(page, hits[0])
    box = pymupdf.Rect(30, hit.y0 - above, page.rect.width - 30, hit.y1 + below)
    return place("geo", page, box, caption, hit + (-3, -3, 3, 3))


def text_near(page, text, near):
    """Display box of the match of text closest to a display point."""
    hits = [to_display(page, h) for h in page.search_for(text)]
    return min(hits, key=lambda h: abs(h.x0 - near.x) + abs(h.y0 - near.y)) if hits else None


def found_text(page, text, pad=(-30, -20, 30, 20), extend=None):
    """Display box of the first match of text on a page (optionally joined with a second text)."""
    hits = page.search_for(text)
    if not hits:
        return None
    box = to_display(page, hits[0])
    if extend:
        more = page.search_for(extend)
        if more:
            box |= to_display(page, more[0])
    return box + pad


RENDERS = {}


def picture(docs, p):
    """PNG of a place. Two resolutions only, so each page is rendered at most twice."""
    page = docs[p["doc"]][p["page"] - 1]
    box = p["box"] & page.rect
    dpi = 110 if box.width * 110 / 72 <= MAX_PX else 55
    image = crop(page, box, dpi=dpi, pad=0, cache=RENDERS.setdefault(p["doc"], {}))
    if p.get("mark"):
        if image.alpha:
            image = pymupdf.Pixmap(image, 0)
        image = pymupdf.Pixmap(pymupdf.csRGB, image) if image.n != 3 else pymupdf.Pixmap(image)
        s = dpi / 72
        m = pymupdf.IRect(int(p["mark"].x0 * s), int(p["mark"].y0 * s), int(p["mark"].x1 * s), int(p["mark"].y1 * s))
        red = (220, 30, 30) + (255,) * (image.n - 3)
        for edge in ((m.x0, m.y0, m.x1, m.y0 + 3), (m.x0, m.y1 - 3, m.x1, m.y1),
                     (m.x0, m.y0, m.x0 + 3, m.y1), (m.x1 - 3, m.y0, m.x1, m.y1)):
            image.set_rect(pymupdf.IRect(edge) & image.irect, red)
    return base64.b64encode(image.tobytes("png")).decode()


# ---------- the checks ----------

def run(geo, plans, regions=None):
    """regions: Test 7 view boxes {page: [view]}, used to find foundation plans and footing details."""
    cached = Gemini(offline=True)
    regions = regions or {}
    names = identify(plans, cached)
    sheet_page = {plain(s): n for n, s in names.items()}
    out, passed = [], []

    def finding(check, severity, title, message, places=(), because=()):
        out.append({"check": check, "severity": severity, "title": title, "message": message,
                    "places": [p for p in places if p and p["box"] is not None], "because": list(because)})

    # Drawing references (Test 10)
    has_text = {page.number + 1: bool(page.get_text("words")) for page in plans}
    marks, found = {}, []
    for page in plans:
        n = page.number + 1
        phrases = read_phrases(page)
        marks[plain(names[n])] = detail_marks(phrases, names[n])
        for c in callouts(phrases, names[n]):
            c["from_page"], c["from_sheet"] = n, names[n]
            found.append(c)
    resolve(found, marks, names, has_text)
    errors = defaultdict(list)
    for c in found:
        if not c["status"].startswith("ok") and not c["status"].startswith("can't check"):
            errors[(c["raw"], c["status"])].append(c)
    for (raw, status), cs in sorted(errors.items(), key=lambda kv: kv[1][0]["from_page"]):
        sheets = sorted({c["from_sheet"] for c in cs})
        pics = []
        for c in cs[:2]:
            page = plans[c["from_page"] - 1]
            phrase = to_display(page, c["box"])
            mark = text_near(page, raw, phrase.tl) or text_near(page, raw.split()[-1], phrase.tl) or phrase
            pics.append(place("plans", page, mark + (-260, -70, 260, 70),
                              f"{c['from_sheet']} (page {c['from_page']}): \"{raw}\"", mark + (-4, -4, 4, 4)))
        finding("drawing references", "problem", f"Reference \"{raw}\" does not resolve",
                f"{status}. Called from {', '.join(sheets)}" + (f" ({len(cs)} places)" if len(cs) > 1 else "") + ".", pics)
    cant = [c for c in found if c["status"].startswith("can't check")]
    if cant:
        targets = Counter(c["sheet"] for c in cant)
        finding("drawing references", "review", f"{len(cant)} references point at sheets with no text",
                "These target civil sheets drawn as images, so the detail can't be confirmed by text: "
                + ", ".join(f"{t} ({k})" for t, k in sorted(targets.items())) + ". Check by eye.")
    passed.append(f"Drawing references: {sum(c['status'].startswith('ok') for c in found)} of {len(found)} callouts resolve.")

    # Report facts, cited reports, bearing, seismic (Tests 14, 16)
    found_reports = reports(geo)
    report_facts = {}
    for r in found_reports:
        para, _ = facts.from_report(geo, r, cached)
        report_facts[r["id"]] = (para or []) + facts.seismic_from_report(geo, r)
    s101 = plans[sheet_page["S101"] - 1]
    hits = s101.search_for("ALLOW SOIL BEARING PRESSURES")
    table = table_at(s101, (hits[0].tl + hits[0].br) / 2)
    drawing = (facts.from_bearing_table(read_rows(s101, table), "S-101", s101.number + 1)
               + facts.notes_facts(s101.get_text(), "S-101", s101.number + 1)
               + facts.seismic_from_notes(s101.get_text(), "S-101", s101.number + 1)
               + footings.grade_facts(s101.get_text(), "S-101", s101.number + 1))
    table_box = to_display(s101, table[0]) + (-20, -40, 20, 20)
    soil_notes = found_text(s101, "REFER TO GEOTECHNICAL REPORT", pad=(-20, -20, 500, 140))
    page_of = {r["id"]: r for r in found_reports}

    missing = checks.cited_reports_present(found_reports, drawing, report_facts)
    for m in missing:
        pics = [place("plans", s101, soil_notes, "S-101 soil notes: reports the design relies on",
                      found_text(s101, "ADDENDUM DATED OCTOBER 22", pad=(-4, -4, 4, 4)))]
        pics.append(report_spot(geo[92], "Geotechnical parameters", "2020 report p93: footing values to come from 2019a and 2019b",
                                above=40, below=60))
        pics.append(report_spot(geo[94], "2019b", "2020 report p95: 2019b is the Oct 22, 2019 addendum", above=20, below=40))
        finding("cited reports", "problem", f"Geotechnical report dated {m['missing']} is missing",
                m["message"] + ". Ask the applicant for it: the 2020 report says footing values come from it, "
                "so bearing and seismic values can't be fully confirmed until it is seen.", pics, m["because"])

    def quote_of(rid, kinds):
        """Page and quote of the first fact of these kinds in a report, in the order the kinds are listed."""
        for kind in kinds:
            for f in report_facts.get(rid, []):
                src = f.get("source", {})
                if f["type"] == kind and src.get("quote") and src.get("page"):
                    return src["page"], src["quote"]
        return None
    for name, result in (("bearing", checks.bearing(found_reports, drawing, report_facts)),
                         ("seismic", checks.seismic(found_reports, drawing, report_facts))):
        matching = sum(r["result"] == "match" for r in result["rows"])
        passed.append(f"{name.title()}: {matching} of {len(result['rows'])} S-101 values match the governing report "
                      f"{result['governing']} (latest report cited on S-101 that gives them).")
        olders = [f for f in result["findings"] if f["message"].startswith(tuple(checks.BEARING + checks.SEISMIC)) and "older report" in f["message"]]
        for f in result["findings"]:
            if "are missing and may change" in f["message"] or f in olders:
                continue
            pics = [place("plans", s101, table_box if name == "bearing" else found_text(s101, "SITE CLASS:", pad=(-40, -60, 420, 120)), "S-101")]
            if name == "seismic" and "Newer report" in f["message"]:
                g = geo[92]
                pics.append(place("geo", g, found_text(g, "SITE SEISMIC PARAMETERS", pad=(-30, -10, 380, 230)), "2020 report p93 seismic table"))
            finding(name, f["severity"], "Drawing values differ from a newer report" if "Newer" in f["message"] else f["message"][:80],
                    f["message"], pics)
        if olders:
            rid = olders[0]["message"].split("older report ")[1].split(" ")[0]
            pics = [place("plans", s101, table_box if name == "bearing" else found_text(s101, "SITE CLASS:", pad=(-40, -60, 420, 120)), "S-101")]
            found_quote = quote_of(rid, ["allowable_bearing"] + checks.BEARING if name == "bearing" else checks.SEISMIC)
            if found_quote:
                pg, quote = found_quote
                pics.append(report_spot(geo[pg - 1], quote[:40], f"report {rid} p{pg}", above=60, below=260))
            finding(name, "review", f"Older report {rid} gives different {name} values",
                    "; ".join(f["message"].split(";")[0] for f in olders) + f". S-101 follows {result['governing']}; confirm it governs.", pics)

    # Seals (Test 15)
    by_page, sheet_dates = {}, {}
    for page in plans:
        n = page.number + 1
        block = title_block.read(page, cached)
        if block is not None:
            by_page[n], sheet_dates[n] = block["seals"], block["date_iso"]
    send, shared = seals.plan(plans, names, skip=set(by_page))
    for page in plans:
        n = page.number + 1
        if n not in by_page:
            by_page[n], sheet_dates[n] = seals.from_text(page), None
    got, problems = seals.read_batch(plans, names, send, cached) if send else ({}, [])
    for n, m in list(shared.items()) + [(k, k) for k in send]:
        for seal in (got or {}).get(m, []):
            if not any(s.get("expires_iso") == seal["expires_iso"] for s in by_page[n]):
                by_page[n].append(seal)
    set_date = sheet_dates[1]
    page_by_name = {v: k for k, v in names.items()}
    for f in seals.expiry(by_page, names, set_date, sheet_dates):
        first = plans[page_by_name[f["sheets"][0]] - 1]
        w, h = first.rect.width, first.rect.height
        if "text" in f["sources"]:
            hit = [to_display(first, wd[:4]) for wd in first.get_text("words") if wd[4].lower().startswith("renewal")]
            box = hit[0] + (-140, -220, 140, 40) if hit else None
        elif "STRUCTURAL" in f["message"].upper():
            image = seals.stamp_image(first)
            box = next((to_display(first, i["bbox"]) + (-10, -10, 10, 10) for i in first.get_image_info(hashes=True)
                        if i["digest"].hex() == image), None)
        else:
            box = pymupdf.Rect(0.80 * w, 0.80 * h, 0.95 * w, h)
        if box is None:
            box = pymupdf.Rect(0.80 * w, 0.55 * h, w, h)
        finding("seals", f["severity"], f["message"].split(",")[0] if f["severity"] == "problem" else "Sheet with no seal",
                f"{f['message']}. Sheets: {', '.join(map(str, f['sheets']))}. Read from: {', '.join(f['sources']) or 'nothing found'}"
                + (" (vision only: confirm by eye)." if "vision only" in f["sources"] else "."),
                [place("plans", first, box, f"{f['sheets'][0]} title block")])
    passed.append(f"Seals: {sum(1 for v in by_page.values() if v)} of {len(plans)} sheets have a seal read; set date {set_date} (TS-00).")

    # Footing size (Test 17)
    pages = []
    for name in ("S201", "S202", "S203"):
        n = sheet_page.get(name)
        if n and str(n) in regions:
            page = plans[n - 1]
            pages.append((page, names[n], [{"number": v.get("number"), "title": v.get("title"), "box": from_box_2d(page, v["box_2d"])}
                                           for v in regions[str(n)] if v["kind"] == "view"]))
    if pages:
        plans_found = footings.footings(pages)
        note = ("Depth is measured from the reference finish floor. S-101 note 4 asks for 1'-0\" below finish grade or floor, "
                "whichever is lower. Exterior grade is on the civil drawings (images, not read): confirm grade is not below the floor.")
        result = footings.check(plans_found, drawing, note)
        for row in result["rows"]:
            passed.append(f"Footing size, {row['where']}: {row['width']:g}\" wide, bottom {row['depth_below_floor']:g}\" below floor, "
                          f"{row['thickness']:g}\" thick (from {', '.join(row['details'])}); minimum 12\". "
                          f"Allowable bearing for this size {row.get('allowable_psf', 0):,.0f} psf.")
        for f in result["findings"]:
            pics = []
            for (page, _sheet, views) in pages:
                for v in views:
                    if "FOUNDATION PLAN" in (v.get("title") or "").upper() and v["box"].width:
                        pics.append(place("plans", page, v["box"], f"{_sheet} {v['title']}"))
            short = "Footing depth measured from floor, not grade" if f["message"].startswith("Depth is measured") else f["message"][:80]
            finding("footing size", f["severity"], short, f["message"], pics[:2])
    return out, passed


# ---------- the page ----------

STYLE = """
body{font:15px/1.5 system-ui,Segoe UI,sans-serif;margin:0;background:#f6f6f4;color:#1d1d1b}
header{background:#1d2b36;color:#fff;padding:20px 28px}header h1{margin:0 0 4px;font-size:22px}
header p{margin:0;opacity:.85}main{max-width:1100px;margin:0 auto;padding:20px}
.summary{display:flex;gap:12px;margin:0 0 20px}.summary div{background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px 16px}
.summary b{font-size:22px;display:block}
.card{background:#fff;border:1px solid #ddd;border-left:6px solid #999;border-radius:8px;margin:0 0 18px;padding:16px 20px}
.card.problem{border-left-color:#c0392b}.card.review{border-left-color:#d68910}
.tag{display:inline-block;font-size:12px;font-weight:600;padding:2px 8px;border-radius:10px;margin-right:6px;text-transform:uppercase;letter-spacing:.03em}
.problem .sev{background:#fbe3e0;color:#922b21}.review .sev{background:#fdf0d5;color:#7e5109}.chk{background:#eceff1;color:#37474f}
h2{font-size:17px;margin:8px 0 6px}.because{color:#555;font-size:14px;margin:6px 0 0 18px}
figure{margin:12px 0 0;display:inline-block;vertical-align:top;max-width:100%}figure img{max-width:100%;border:1px solid #ccc;border-radius:4px}
figcaption{font-size:13px;color:#555}.decide{margin-top:12px;padding-top:10px;border-top:1px dashed #ddd;font-size:14px}
.decide label{margin-right:14px}.decide textarea{width:100%;margin-top:6px;min-height:34px;font:inherit}
.passed li{margin:4px 0}button{font:inherit;padding:6px 14px;border-radius:6px;border:1px solid #1d2b36;background:#1d2b36;color:#fff;cursor:pointer}
"""

SCRIPT = """
const key='findings-'+document.body.dataset.set;const saved=JSON.parse(localStorage.getItem(key)||'{}');
document.querySelectorAll('.card').forEach(c=>{const id=c.id,s=saved[id]||{};
 c.querySelectorAll('input').forEach(i=>{i.checked=s.decision===i.value;i.onchange=()=>{save(id,{decision:i.value})}});
 const t=c.querySelector('textarea');t.value=s.note||'';t.oninput=()=>save(id,{note:t.value});});
function save(id,part){saved[id]=Object.assign(saved[id]||{},part);localStorage.setItem(key,JSON.stringify(saved));}
function download(){const out=[...document.querySelectorAll('.card')].map(c=>({id:c.id,title:c.dataset.title,...(saved[c.id]||{})}));
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],{type:'application/json'}));
 a.download='reviewer_decisions.json';a.click();}
"""


def write_html(findings, passed, docs, path, title):
    findings = sorted(findings, key=lambda f: (f["severity"] != "problem", f["check"]))
    counts = Counter(f["severity"] for f in findings)
    e = html.escape
    cards = []
    for i, f in enumerate(findings, 1):
        pics = "".join(f'<figure><img src="data:image/png;base64,{picture(docs, p)}" alt=""><figcaption>{e(p["caption"])}</figcaption></figure>'
                       for p in f["places"])
        because = "".join(f"<li>{e(b)}</li>" for b in f["because"])
        cards.append(
            f'<section class="card {f["severity"]}" id="F{i}" data-title="{e(f["title"])}">'
            f'<span class="tag sev">{e(f["severity"])}</span><span class="tag chk">{e(f["check"])}</span><span class="tag chk">F{i}</span>'
            f'<h2>{e(f["title"])}</h2><div>{e(f["message"])}</div>'
            + (f'<ul class="because">{because}</ul>' if because else "") + pics +
            f'<div class="decide"><b>Reviewer:</b> '
            + "".join(f'<label><input type="radio" name="d{i}" value="{v}"> {t}</label>'
                      for v, t in (("agree", "Agree, send to applicant"), ("not_a_problem", "Not a problem"), ("unsure", "Unsure")))
            + '<textarea placeholder="Note"></textarea></div></section>')
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><style>{STYLE}</style></head><body data-set="{e(title)}">
<header><h1>{e(title)}</h1><p>Generated {date.today().isoformat()} by the review pipeline. Every value was read from the PDFs; checks are rules, not a model. Pictures show where each finding is.</p></header>
<main><div class="summary"><div><b>{counts.get("problem", 0)}</b>problems</div><div><b>{counts.get("review", 0)}</b>to review</div>
<div><b>{len(passed)}</b>checks passed</div><div style="margin-left:auto;border:0;background:none"><button onclick="download()">Download decisions</button></div></div>
{''.join(cards)}
<section class="card passed"><h2>Checks that passed</h2><ul>{''.join(f'<li>{e(p)}</li>' for p in passed)}</ul></section>
</main><script>{SCRIPT}</script></body></html>"""
    path.write_text(page, encoding="utf-8")
    return counts
