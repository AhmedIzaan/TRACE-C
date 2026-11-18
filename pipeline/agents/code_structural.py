"""Structural code agent, first version (T8.2; docs/AGENTS.md): the seismic design values a document states, checked against each other and against the code library. Rules only, no model.

It reads the facts the facts step stored (`ss`, `s1`, `fa`, `fv`, `sms`, `sm1`, `sds`, `sd1`, `site_class`, `risk_category`, `seismic_design_category`) and, per document (a report, or the
drawing set), checks what the document itself says:

1. **The chain** (ASCE 7 11.4.3 and 11.4.4): `SMS = Fa x Ss`, `SM1 = Fv x S1`, `SDS = 2/3 SMS`, `SD1 = 2/3 SM1`. A link whose stated value is off by more than rounding is one finding for the
   document (`code.seismic_values`), listing each broken link.
2. **The seismic design category** (11.6): the category the document states against the category its own `SDS`, `SD1`, `S1` and risk category give by the library's tables
   (`code.seismic_category`). The risk category comes from the document, else from the drawings if they state one value.

Only values that passed the facts step's own checks (`ok`) count; a topic a document states with more than one value (for example a table of site classes) is skipped, never guessed. The limits come
from `ctx.code("ASCE7", section="11.6")` for the county's adopted edition: with no library entry the category check says nothing. It does **not** look up `Fa` or `Fv` from the site class (the library
holds no site-coefficient tables yet), check wind, or compare drawings with reports (the `drawings_vs_reports` agent does). Every finding is "possible" or "issue" for a person to confirm.

Fingerprint keys: the document's number (else firm, else title or file name) and date, then the broken links or the word `sdc`.
"""
from .base import Agent, Finding
from .report_citations import month_year, page_source, report_keys

ABS_TOL = 0.006      # a value printed to three places can be off by this much from the exact product
REL_TOL = 0.01
SEVERE = "ABCDEF"    # order of seismic design categories, least to most severe


def close(stated, computed):
    return abs(stated - computed) <= max(ABS_TOL, REL_TOL * abs(computed))


def only(facts, topic, numeric=True):
    """The one fact of `topic` when all its usable facts say the same thing; None when there is none or they disagree."""
    found = [f for f in facts if f["topic"] == topic and f["ok"] and (f["value_num"] is not None if numeric else f["value_text"])]
    key = (lambda f: f["value_num"]) if numeric else (lambda f: f["value_text"].strip().upper())
    return found[0] if found and len({key(f) for f in found}) == 1 else None


def number(fact):
    return None if fact is None else fact["value_num"]


def letter(value, limits, letters):
    """The letter for `value` by ascending limits: below the first limit -> first letter, ... at or above the last -> last letter."""
    for limit, name in zip(limits, letters):
        if value < limit:
            return name
    return letters[len(limits)]


def category(tables, sds, sd1, s1, risk):
    """The seismic design category from the library's 11.6 values, or None when the library does not say enough."""
    try:
        high = risk.strip().upper() == "IV"
        key = "risk_category_IV" if high else "risk_category_I_to_III"
        by_sds = [v for k, v in tables[key].items() if k.startswith("sds")]
        by_sd1 = [v for k, v in tables[key].items() if k.startswith("sd1")]
        sds_limits, sd1_limits = tables["sds_limits_g"][:len(by_sds) - 1], tables["sd1_limits_g"][:len(by_sd1) - 1]
        picked = max(letter(sds, sds_limits, by_sds), letter(sd1, sd1_limits, by_sd1), key=SEVERE.index)
        if s1 >= tables["f_for_risk_category_IV_if_s1_at_least_g" if high else "e_if_s1_at_least_g"]:
            picked = "F" if high else "E"
        return picked
    except (KeyError, TypeError, ValueError):
        return None


class CodeStructural(Agent):
    id = "code_structural"
    version = "1"
    discipline = "structural"
    config_schema = {}

    def run(self, ctx, config):
        docs = {d["id"]: d for d in ctx.documents()}
        pages = {p["id"]: p for p in ctx.pages()}
        facts = [f for f in ctx.facts() if f["document_id"] in docs]
        drawing_risk = only([f for f in facts if docs[f["document_id"]]["kind"] == "drawing_set"], "risk_category", numeric=False)
        entry = ctx.code("ASCE7", section="11.6")
        tables = (entry or {}).get("key_values") or {}
        edition = (entry or {}).get("edition")
        out = []
        for doc_id, doc in docs.items():
            mine = [f for f in facts if f["document_id"] == doc_id]
            if not mine:
                continue
            name = f"{month_year(doc['date'])} report" if doc["kind"] == "report" and doc["date"] else ("the drawings" if doc["kind"] == "drawing_set" else doc["firm"] or doc["file_name"] or "a document")
            who = [str(k) for k in (report_keys(doc) if doc["kind"] == "report" else [doc["title"] or doc["file_name"] or "", doc["date"] or ""])]

            def evidence(*used):
                return [{"document_id": f["document_id"], "page_id": f["page_id"], "box": f["box"], "quote": f["quote"], "source": page_source(pages.get(f["page_id"])), "role": "value"}
                        for f in used if f is not None]
            ss, s1, fa, fv, sms, sm1, sds, sd1 = (only(mine, t) for t in ("ss", "s1", "fa", "fv", "sms", "sm1", "sds", "sd1"))

            # 1. the chain
            computed_sms = number(fa) * number(ss) if fa and ss else None
            computed_sm1 = number(fv) * number(s1) if fv and s1 else None
            base_sms = number(sms) if sms else computed_sms
            base_sm1 = number(sm1) if sm1 else computed_sm1
            broken = []
            for label, stated, expected, rule, used in (
                    ("SMS", sms, computed_sms, "Fa x Ss", (fa, ss, sms)), ("SM1", sm1, computed_sm1, "Fv x S1", (fv, s1, sm1)),
                    ("SDS", sds, None if base_sms is None else base_sms * 2 / 3, "2/3 x SMS", (sms or fa, sds)),
                    ("SD1", sd1, None if base_sm1 is None else base_sm1 * 2 / 3, "2/3 x SM1", (sm1 or fv, sd1))):
                if stated is not None and expected is not None and not close(number(stated), expected):
                    broken.append((label, number(stated), expected, rule, used))
            if broken:
                listed = "; ".join(f"{label} is stated as {s:g} g but {rule} gives {e:.3f} g" for label, s, e, rule, _ in broken)
                out.append(Finding("code.seismic_values", "issue", f"In {name}, the seismic design values do not follow from each other: {listed}.",
                                   evidence(*{id(f): f for *_, used in broken for f in used if f is not None}.values()), [*who, *(b[0] for b in broken)],
                                   code_ref={"code": "ASCE7", "edition": edition, "section": "11.4.3"}, group_key="code.seismic_values|" + "|".join(who),
                                   info={"links": [{"value": b[0], "stated": b[1], "computed": round(b[2], 4), "rule": b[3]} for b in broken]}))

            # 2. the seismic design category
            stated_sdc = only(mine, "seismic_design_category", numeric=False)
            risk = only(mine, "risk_category", numeric=False) or drawing_risk
            if stated_sdc and sds and sd1 and s1 and risk and tables:
                expected_sdc = category(tables, number(sds), number(sd1), number(s1), risk["value_text"])
                said = stated_sdc["value_text"].strip().upper()
                if expected_sdc and said != expected_sdc:
                    out.append(Finding("code.seismic_category", "issue",
                                       f"In {name}, the seismic design category is stated as {said}, but its own values (SDS {number(sds):g} g, SD1 {number(sd1):g} g, S1 {number(s1):g} g, risk category "
                                       f"{risk['value_text'].strip()}) give {expected_sdc} by the tables of ASCE 7 {edition} section 11.6.",
                                       evidence(stated_sdc, sds, sd1, s1, risk), [*who, "sdc"], code_ref={"code": "ASCE7", "edition": edition, "section": "11.6"},
                                       group_key="code.seismic_category|" + "|".join(who), info={"stated": said, "computed": expected_sdc}))
        return out
