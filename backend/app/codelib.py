"""The code library (T2.6, decision P11): section numbers, titles, our own short summaries and key values of building-code sections.
No code text, here or in the seed files. The seed is `config/code_library/<code>-<edition>.yaml` (shape: `config/schemas/code_library.schema.json`);
`config/code_library/editions.yaml` says which editions exist and how they relate. `scripts/load_code_library.py` loads it.

- `check(doc)`: every problem of a seed file as a string (empty: valid): the schema, no repeated section, the code and edition are known, the
  summary and title carry no long quotation (a quoted run of 8 words or more is code text copied in), `related` refs point to sections that
  exist (or to an edition we list as not seeded), `key_values.fact_topics` are real fact topics.
- `upsert(conn, doc)`: insert, update or leave each section; returns `{inserted, updated, unchanged, stale}`. Idempotent.
- `get(session, code, edition, section)` -> dict or None (`Context.code`); `search(session, code, edition, prefix=None, q=None)` -> [dict].
- `parse_edition("2019 CBC")` -> ("CBC", "2019"): how a drawing names a code; `adopted_asce7`, `based_on`, `entry_for` map editions.
"""
import json
import re
from functools import lru_cache

import yaml
from jsonschema import Draft202012Validator
from sqlalchemy import select, text

from . import config
from .models import CodeSection

DIR = config.CONFIG_DIR / "code_library"
SUMMARY_MAX = 400
QUOTE_WORDS = 8          # a quoted run this long or longer is treated as copied text
QUOTED = re.compile(r'"([^"]*)"|“([^”]*)”')
FIELDS = ("title", "summary", "key_values", "related", "source_note")


@lru_cache(maxsize=1)
def editions():
    """`config/code_library/editions.yaml`: {code: {label, names, editions: {edition: {seeded, asce7, based_on}}}}."""
    return yaml.safe_load((DIR / "editions.yaml").read_text(encoding="utf-8"))["codes"]


@lru_cache(maxsize=1)
def _schema():
    schema = json.loads((config.CONFIG_DIR / "schemas" / "code_library.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


@lru_cache(maxsize=1)
def fact_topics():
    """The fact topic names (pipeline/data/fact_topics.yaml), or None when that file is not in this image."""
    for base in (config.CONFIG_DIR.parent / "pipeline" / "data",):
        path = base / "fact_topics.yaml"
        if path.exists():
            return set(yaml.safe_load(path.read_text(encoding="utf-8"))["topics"])
    return None


def split_ref(ref):
    """'ASCE7 7-16 11.6' -> ('ASCE7', '7-16', '11.6')."""
    code, edition, section = ref.split(" ", 2)
    return code, edition, section


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def long_quotes(value):
    """Quoted runs of QUOTE_WORDS words or more in any string of `value`."""
    found = []
    for s in _strings(value):
        for m in QUOTED.finditer(s):
            quote = m.group(1) or m.group(2) or ""
            if len(quote.split()) >= QUOTE_WORDS:
                found.append(quote)
    return found


def load_all():
    """Every seed file as {(code, edition): doc}, in file-name order."""
    docs = {}
    for path in sorted(DIR.glob("*.yaml")):
        if path.name == "editions.yaml":
            continue
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        docs[(doc["code"], str(doc["edition"]))] = doc
    return docs


def check(doc, known=None):
    """Problems of one seed file (a list of strings). `known`: {(code, edition): set of section numbers} of all seed files, to resolve
    `related`; without it only the references' form is checked."""
    problems = [f"{'/'.join(str(p) for p in e.absolute_path) or 'file'}: {e.message}" for e in Draft202012Validator(_schema()).iter_errors(doc)]
    if problems:
        return problems
    code, edition = doc["code"], str(doc["edition"])
    listed = editions()[code]["editions"] if code in editions() else {}
    if edition not in listed:
        problems.append(f"{code} {edition} is not in editions.yaml")
    seen = set()
    topics = fact_topics()
    for s in doc["sections"]:
        where = f"{code} {edition} {s['section']}"
        if s["section"] in seen:
            problems.append(f"{where}: section listed twice")
        seen.add(s["section"])
        for field in ("title", "summary", "key_values", "source_note"):
            for q in long_quotes(s.get(field)):
                problems.append(f"{where}: {field} has a quotation of {len(q.split())} words (no code text, P11)")
        for ref in s.get("related", []):
            c, ed, sec = split_ref(ref)
            info = editions().get(c, {}).get("editions", {}).get(ed)
            if info is None:
                problems.append(f"{where}: related {ref!r} names an edition not in editions.yaml")
            elif known is not None and info.get("seeded") and sec not in known.get((c, ed), set()):
                problems.append(f"{where}: related {ref!r} is not a section of the library")
        for topic in (s.get("key_values") or {}).get("fact_topics", []):
            if topics is not None and topic not in topics:
                problems.append(f"{where}: fact topic {topic!r} is not in fact_topics.yaml")
    return problems


def check_all():
    """Problems of every seed file, plus: every seeded edition in editions.yaml has a file and every file's edition is listed."""
    docs = load_all()
    known = {k: {s["section"] for s in d["sections"]} for k, d in docs.items()}
    problems = []
    for (code, edition), doc in docs.items():
        problems += check(doc, known)
    for code, info in editions().items():
        for edition, e in info["editions"].items():
            if e.get("seeded") and (code, edition) not in docs:
                problems.append(f"{code} {edition} is seeded in editions.yaml but has no file")
    return problems


def _row(section, doc):
    return {"title": section["title"], "summary": section["summary"], "key_values": section.get("key_values") or {},
            "related": section.get("related") or [], "source_note": section.get("source_note") or doc["source_note"]}


def upsert(conn, doc):
    """Write one seed file through `conn` (a connection of the table's owner); the caller commits. Sections that are in the table but no
    longer in the file are counted as `stale` and left alone. Raises ValueError on an invalid file."""
    problems = check(doc)
    if problems:
        raise ValueError("; ".join(problems[:5]))
    code, edition = doc["code"], str(doc["edition"])
    have = {r.section: r for r in conn.execute(select(CodeSection).where(CodeSection.code == code, CodeSection.edition == edition)).all()}
    counts = {"inserted": 0, "updated": 0, "unchanged": 0}
    for s in doc["sections"]:
        new = _row(s, doc)
        old = have.get(s["section"])
        if old is None:
            conn.execute(CodeSection.__table__.insert().values(id=_new_id(), code=code, edition=edition, section=s["section"], **new))
            counts["inserted"] += 1
        elif any(getattr(old, f) != new[f] for f in FIELDS):
            conn.execute(CodeSection.__table__.update().where(CodeSection.id == old.id).values(**new, updated_at=text("now()")))
            counts["updated"] += 1
        else:
            counts["unchanged"] += 1
    counts["stale"] = len(set(have) - {s["section"] for s in doc["sections"]})
    return counts


def _new_id():
    import uuid
    return str(uuid.uuid4())


def plain(row):
    return {"code": row.code, "edition": row.edition, "section": row.section, "title": row.title, "summary": row.summary,
            "key_values": row.key_values, "related": row.related, "source_note": row.source_note}


def get(session, code, edition, section):
    """The entry as a dict, or None."""
    row = session.scalars(select(CodeSection).where(CodeSection.code == code, CodeSection.edition == str(edition), CodeSection.section == str(section))).first()
    return plain(row) if row else None


def _number_key(section):
    """Sort key for section numbers: '1603.1.10' after '1603.1.9'."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"[.\-\s]+", section)]


def search(session, code=None, edition=None, prefix=None, q=None, limit=500):
    """Entries by code, edition, section-number prefix ("1613" gives 1613 and 1613.2.5; "R403" gives its sections) and/or text in the
    title or summary. Sorted by code, edition, section number."""
    query = select(CodeSection)
    if code:
        query = query.where(CodeSection.code == code)
    if edition:
        query = query.where(CodeSection.edition == str(edition))
    if prefix:
        esc = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(CodeSection.section.like(esc + "%", escape="\\"))
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(CodeSection.title.ilike(f"%{esc}%", escape="\\") | CodeSection.summary.ilike(f"%{esc}%", escape="\\")
                            | CodeSection.section.ilike(f"%{esc}%", escape="\\"))
    rows = session.scalars(query.limit(limit * 4)).all()
    rows.sort(key=lambda r: (r.code, r.edition, _number_key(r.section)))
    return [plain(r) for r in rows[:limit]]


# --- editions -----------------------------------------------------------------------------------------------------------------

def parse_edition(stated):
    """How a drawing names the code ("2019 CBC", "California Building Code (CBC) 2016", "ASCE 7-10", "2018 International Building Code")
    as (code, edition), or None when it names no code and edition we know, or is not clear: two codes (IBC and CBC), or two different
    years. Only ASCE 7 is named when other codes are not ("2016 CBC, ASCE 7-10" gives the CBC). The edition is not checked against editions.yaml."""
    t = re.sub(r"\s+", " ", " " + re.sub(r"[^a-z0-9/\- ]", " ", (stated or "").lower()) + " ")
    named = [code for code, info in editions().items() if code != "ASCE7" and any(f" {n} " in t for n in info["names"])]
    if len(named) > 1:
        return None
    if named:
        years = set(re.findall(r"(?<![\d-])((?:19|20)\d\d)(?!\d)", t))
        return (named[0], years.pop()) if len(years) == 1 else None
    asce = set(re.findall(r" asce(?:/sei)? ?7-(\d\d) ", t))
    return ("ASCE7", f"7-{asce.pop()}") if len(asce) == 1 else None


def edition_info(code, edition):
    """editions.yaml's entry of the edition ({seeded, asce7, based_on}), or None."""
    return editions().get(code, {}).get("editions", {}).get(str(edition))


def adopted_asce7(code, edition):
    """The ASCE 7 edition an IBC, CBC or IRC edition adopts, or None."""
    return (edition_info(code, edition) or {}).get("asce7")


def based_on(code, edition):
    """('IBC', '2018') for CBC 2019: the model-code edition a state code is based on, or None. IBC 2012 and the like come back as listed."""
    ref = (edition_info(code, edition) or {}).get("based_on")
    return tuple(ref.split(" ", 1)) if ref else None


def entry_for(session, code, edition, section):
    """`get`, and when there is none for a state code, the entry of the model code it is based on (CBC 2019 1613.2.5 falls back to IBC 2018 1613.2.5).
    The result has `via` = the "<CODE> <edition>" it was found under when that is not what was asked for."""
    found = get(session, code, edition, section)
    if found:
        return found
    base = based_on(code, edition)
    if base:
        found = get(session, base[0], base[1], section)
        if found:
            return {**found, "via": f"{base[0]} {base[1]}"}
    return None
