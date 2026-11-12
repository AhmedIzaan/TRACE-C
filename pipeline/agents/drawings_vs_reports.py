"""Drawings vs reports (docs/AGENTS.md §5): design values stated on the drawings next to the same values in each
geotechnical report.

The facts step reads the values (data). `fact_read.compare` puts each topic's drawing values beside each report's and
names the outcome with rules only (match, matches_latest, matches_older, differs, drawing_only, report_only). This agent
turns the outcomes a reviewer must look at into findings, with the same grouping and the same sentences the Findings
page used to build on its own (frontend/lib/findings.ts `compareFindings`).

Findings:
- `compare.differs` (issue): the drawings give a value no report shares with them.
- `compare.older_report` (possible): the drawings match an older report, not the newest one.
Topics that differ from the same reports in the same way are one finding that lists each value (a report that moved to
a newer code changes every seismic value at once). Matches, "drawing only" and "report only" are not findings.

Reports are ordered by their date, oldest first; reports with no date or the same date keep upload order, so the
"newest" report is the last one. Only facts that passed every check (`ok`) are compared.

Fingerprint keys (never ids, pages or boxes): the grouped fact topics sorted (e.g. `ss`, `s1`), then the word `vs`,
then, for each report that disagrees (sorted), its number (else firm, else title) and its date.
"""
from pipeline import fact_read

from .base import Agent, Finding
from .report_citations import month_year, page_source, report_keys

SHORT = 60   # characters of one printed value kept in a sentence

# status -> (finding kind, severity, label, hint). Only these are findings.
TODO = {
    "differs": ("compare.differs", "issue", "Differs", "The drawings and the reports give different values."),
    "matches_older": ("compare.older_report", "possible", "Older report only",
                      "The drawings match an older report, not the newest one."),
}


def value_text(fact):
    """"3,000 psf". Units that only say how to compare (text, ratio) are not shown."""
    unit = f" {fact['unit']}" if fact["unit"] and fact["unit"] not in ("text", "ratio") else ""
    return f"{fact['value_text']}{unit}"


def value_short(fact):
    """A value for a sentence: long printed text is cut, the full quote stays in the evidence."""
    v = value_text(fact)
    return v[:SHORT].rstrip() + "…" if len(v) > SHORT else v


def values(facts):
    """Each distinct value once, in the order met: "3,000 psf or 2,000 psf"."""
    return " or ".join(dict.fromkeys(value_short(f) for f in facts))


class DrawingsVsReports(Agent):
    id = "drawings_vs_reports"
    version = "1"
    discipline = "geotech"
    config_schema = {}

    def run(self, ctx, config):
        docs = {d["id"]: d for d in ctx.documents()}
        pages = {p["id"]: p for p in ctx.pages()}
        # Facts in upload order, page, then topic (what `GET /facts/compare` has always used), so the first
        # drawing value and the first report value of a topic are the same ones.
        place = {}
        for f in ctx.facts():
            place.setdefault(f["page_id"], len(place))
        facts = sorted(({**f, "doc": f["document_id"]} for f in ctx.facts() if f["document_id"] in docs),
                       key=lambda f: (place[f["page_id"]], f["topic"]))
        rows = fact_read.compare(facts, {i: {"kind": d["kind"], "date": d["date"], "title": d["title"]} for i, d in docs.items()})

        def name(report):
            doc = docs[report["document"]]
            return f"{month_year(report['date'])} report" if report["date"] else doc["firm"] or doc["file_name"] or "a report"

        names = lambda reports, join: join.join(name(r) for r in reports)
        other_of = lambda row: [r for r in row["reports"] if r["facts"] and not r["same"]]
        groups = {}
        for row in rows:
            if row["status"] not in TODO or not row["drawing"]:
                continue
            key = (row["status"], tuple(sorted(r["document"] for r in other_of(row))))
            groups.setdefault(key, []).append(row)

        out = []
        for rows_ in groups.values():
            row = rows_[0]
            kind, severity, label, hint = TODO[row["status"]]
            reports = [r for r in row["reports"] if r["facts"]]
            agree = [r for r in reports if r["same"]]
            other = [r for r in reports if not r["same"]]
            topic_name = lambda r: fact_read.topic_label(r["topic"])
            other_values = lambda r: values([f for x in other_of(r) for f in x["facts"]])
            if len(rows_) > 1:
                listed = "; ".join(f"{topic_name(r)} {values(r['drawing'])} ({other_values(r)})" for r in rows_)
                if row["status"] == "matches_older":
                    sentence = (f"{len(rows_)} values on the drawings match the {names(agree, ' and ')} but not the "
                                f"{names(other, ' or ')}. Drawings ({names(other, ' / ')}): {listed}.")
                else:
                    sentence = (f"{len(rows_)} values on the drawings differ from the {names(other, ' and ')}. "
                                f"Drawings (reports): {listed}.")
            elif row["status"] == "matches_older":
                sentence = (f"{topic_name(row)}: the drawings say {values(row['drawing'])}, which matches the "
                            f"{names(agree, ' and ')} but not the {names(other, ' or ')} ({other_values(row)}).")
            else:
                says = ", ".join(f"the {name(r)} says {values(r['facts'])}" for r in reports)
                sentence = f"{topic_name(row)}: the drawings say {values(row['drawing'])}; {says}."

            def evidence(fact, role):
                page = pages.get(fact["page_id"])
                return {"document_id": fact["document_id"], "page_id": fact["page_id"], "box": fact["box"],
                        "quote": fact["quote"], "source": page_source(page), "role": role}
            shown = (other or reports)[-2:]   # the reports to look at: those that disagree, the newest two
            topics = sorted(r["topic"] for r in rows_)
            keys = [*topics, "vs", *(k for r in sorted(other, key=lambda r: report_keys(docs[r["document"]]))
                                     for k in report_keys(docs[r["document"]]))]
            out.append(Finding(
                kind, severity, sentence,
                [evidence(row["drawing"][0], "drawing"), *(evidence(r["facts"][0], "report") for r in shown)], keys,
                group_key=f"{kind}|" + "|".join(keys[len(topics) + 1:]),
                info={"status": row["status"], "label": label, "hint": hint,
                      "rows": [{"topic": r["topic"], "label": topic_name(r), "drawing": values(r["drawing"]),
                                "reports": [{"report": name(x), "date": x["date"], "same": x["same"],
                                             "values": values(x["facts"])} for x in r["reports"] if x["facts"]]}
                               for r in rows_]}))
        return out
