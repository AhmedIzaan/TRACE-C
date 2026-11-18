"""T8.2 checks (first version): the `code_structural` agent: the seismic design values a document states, against each other and the library. Rules only; no Gemini, no database.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test71_code_structural.py

1. Consistent values (the chain holds, the category is the one the tables give) make no finding, for a report and for the drawings.
2. A broken link (SMS, SM1, SDS or SD1) is one finding per document listing each; rounding of printed values is not a break.
3. A stated category that the document's own values do not give is a finding; risk category IV and S1 over 0.75 follow the library; a missing risk category or library says nothing.
4. A topic stated twice with different values, or a fact that did not pass the facts step's checks, is skipped, never guessed.
5. The same input gives the same findings and fingerprints; every finding has evidence; the agent is in the registry.
"""
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).parent))

from pipeline.agents import REGISTRY  # noqa: E402
from pipeline.agents.code_structural import CodeStructural, category  # noqa: E402

checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print(f"  ok: {what}")


LIB = yaml.safe_load((REPO / "config" / "code_library" / "asce7-7-16.yaml").read_text(encoding="utf-8"))
ENTRY = next({"code": "ASCE7", "edition": LIB["edition"], "section": s["section"], "key_values": s["key_values"]} for s in LIB["sections"] if s["section"] == "11.6")


class Ctx:
    def __init__(self, facts, entry=ENTRY):
        self._f, self._e = facts, entry
        self._docs = [{"id": "D", "kind": "drawing_set", "title": "Plans", "firm": None, "date": None, "number": None, "file_name": "plans.pdf"},
                      {"id": "R", "kind": "report", "title": None, "firm": "Acme Soils", "date": "2024-03-05", "number": "G-1", "file_name": "r.pdf"}]

    documents = lambda self: self._docs
    pages = lambda self: [{"id": "pD", "pdf_words": 5, "ocr_words": 0}, {"id": "pR", "pdf_words": 5, "ocr_words": 0}]
    facts = lambda self, topic=None: [f for f in self._f if not topic or f["topic"] == topic]
    code = lambda self, code, edition=None, section=None: self._e


def fact(doc, topic, text, num=None, ok=True):
    return {"id": f"{doc}{topic}{text}", "document_id": doc, "page_id": "p" + doc, "topic": topic, "value_text": text, "value_num": num, "unit": "g", "condition": None,
            "quote": f"{topic} {text}", "box": [0, 0, 1, 1], "source": "note", "ok": ok}


def values(doc, **kw):
    """A report's values as a list of facts: numbers as floats, text topics as strings."""
    return [fact(doc, k.replace("_", "", 0), str(v), v if isinstance(v, (int, float)) else None) for k, v in kw.items()]


GOOD = dict(ss=1.5, s1=0.6, fa=1.0, fv=1.5, sms=1.5, sm1=0.9, sds=1.0, sd1=0.6, site_class="C", risk_category="II", seismic_design_category="D")
run = lambda facts, entry=ENTRY: CodeStructural().run(Ctx(facts, entry), {})


def main():
    print("consistent values")
    check(run(values("R", **GOOD)) == [], "a report whose values follow from each other and give the category it states: no finding")
    check(category(ENTRY["key_values"], 1.0, 0.6, 0.6, "II") == "D" and category(ENTRY["key_values"], 0.4, 0.15, 0.3, "III") == "C", "the category function reads the library tables")
    check(category(ENTRY["key_values"], 0.4, 0.1, 0.8, "II") == "E" and category(ENTRY["key_values"], 0.4, 0.1, 0.8, "IV") == "F", "S1 at or over the limit: E, or F for risk category IV")
    check(category(ENTRY["key_values"], 0.2, 0.1, 0.1, "IV") == "C" and category(ENTRY["key_values"], 0.1, 0.05, 0.05, "IV") == "A", "risk category IV uses its own column")
    check(category({}, 1, 1, 1, "II") is None, "no library values: no category")

    print("the chain")
    near = dict(GOOD, sms=1.5004, sds=1.0003)
    check(run(values("R", **near)) == [], "rounding of printed values is not a break")
    f = run(values("R", **dict(GOOD, sms=1.8, sds=1.2)))
    check(len(f) == 1 and f[0].kind == "code.seismic_values" and f[0].severity == "issue", "a wrong SMS (and the SDS that follows the stated SMS): one finding")
    check("SMS is stated as 1.8 g but Fa x Ss gives 1.500 g" in f[0].sentence and "Acme Soils" not in f[0].sentence and "Mar 2024 report" in f[0].sentence, f"it says which link and which report ({f[0].sentence[:95]})")
    f2 = run(values("R", **dict(GOOD, sd1=0.7, sm1=1.2)))
    check(len(f2) == 1 and {l["value"] for l in f2[0].info["links"]} == {"SM1", "SD1"}, "two broken links are listed in one finding")
    check(all(e["quote"] and e["page_id"] and e["box"] for x in f + f2 for e in x.evidence) and len(f[0].evidence) >= 2, "every finding has evidence with quote, page and box")
    check(f[0].code_ref["code"] == "ASCE7" and f[0].code_ref["section"] == "11.4.3", "and a code reference")

    print("the category")
    g = run(values("R", **dict(GOOD, seismic_design_category="C")))
    check(len(g) == 1 and g[0].kind == "code.seismic_category" and "give D" in g[0].sentence and g[0].info == {"stated": "C", "computed": "D"}, f"stated C where the values give D ({g[0].sentence[:80]})")
    check(run(values("R", **dict(GOOD, seismic_design_category="D"))) == [], "stated D: fine")
    iv = run(values("R", **dict(GOOD, risk_category="IV")))
    check(iv == [], "the same values at risk category IV still give D: stated D passes")
    draw = values("D", **dict(GOOD, risk_category=None, seismic_design_category="C"))
    draw = [x for x in draw if x["value_text"] != "None"]
    check(run(draw) == [], "no risk category anywhere: no category check")
    check(len(run(draw + [fact("D", "risk_category", "II")])) == 1, "the drawings' risk category is used for a report that has none")
    mixed = values("R", **{k: v for k, v in dict(GOOD, seismic_design_category="C").items() if k != "risk_category"}) + [fact("D", "risk_category", "II")]
    check(len(run(mixed)) == 1, "a report without its own risk category borrows the drawings'")
    check(run(values("R", **dict(GOOD, seismic_design_category="C")), entry=None) == [], "no library entry: the category is not checked")

    print("what is skipped")
    twice = values("R", **GOOD) + [fact("R", "sms", "2.9", 2.9)]
    check(run(twice) == [], "a topic stated with two different values is skipped")
    check(run(values("R", **dict(GOOD, sms=1.8, sds=1.2)))[0].fingerprint == f[0].fingerprint, "(the same break gives the same fingerprint)")
    notok = [dict(x, ok=False) if x["topic"] == "sms" else x for x in values("R", **dict(GOOD, sms=1.8, sds=1.0))]
    check(run(notok) == [], "a fact that did not pass the facts step's checks is not used")
    check(run([fact("R", "ss", "1.5", 1.5)]) == [], "too few values: nothing to check")

    print("steady")
    broken = values("R", **dict(GOOD, sms=1.8, sds=1.2, seismic_design_category="C")) + values("D", **dict(GOOD, ss=2.0))
    a, b = run(broken), run(list(reversed(broken)))
    check([x.fingerprint for x in a] == [x.fingerprint for x in b] and len(a) == len(b) >= 2, "the same input gives the same findings, in any fact order")
    check(REGISTRY["code_structural"] is CodeStructural and CodeStructural.discipline == "structural", "registered as a structural agent")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
