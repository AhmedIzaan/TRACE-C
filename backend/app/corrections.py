"""Reviewer corrections (T0.11): which values can be corrected, how a correction finds its row again in a later
version, and how `Context` applies it. Extraction rows are never changed; a correction is a row of its own.

Rules, all in this file:
- `ALLOWED`: the tables and fields a correction may name, with the type of the new value. Seal fields are read from the
  sheet (`sheet.sources.read.seals`, the list the seals agent reads), so they are fields of `sheets` written
  `seals.name`, `seals.expiry`, `seals.license_number`; the seal is named in the match key.
- `match_key(table, row, doc, seal)`: what finds "the same thing" in another version, from extraction values only
  (never ids, pages or boxes; never a corrected value, so the key stays the same after the correction). Text is
  upper-cased with spaces collapsed.
    sheets: sheet number as read + kind of its document (when the sheet has no number: its title; with neither: file
            name and page, the weakest key). Two sheets with one key are both corrected.
    seals:  the sheet's key + the seal's name as read ("" when it has none).
    facts:  topic + document (kind, number, firm) + the condition + the quote that states it. A fact whose quote
            changed between versions is a different fact; the correction is not applied to it.
- Applying (`apply`), for a version: a correction made on this version applies to the row it names; if that row is gone
  (the version was extracted again) it applies by match key, as do corrections from earlier versions. Withdrawn ones
  are ignored; for one row and field the newest wins. A correction whose new value equals the extracted value changes
  nothing and is not listed.
"""
import copy

ALLOWED = {
    "sheets": {"number": "text", "title": "text", "seals.name": "text", "seals.expiry": "text", "seals.license_number": "text"},
    "facts": {"value_text": "text", "value_num": "number", "unit": "text"},
}


def norm(value):
    return " ".join(str(value).split()).upper() if value is not None else None


def seals_of(row):
    return ((row.get("sources") or {}).get("read") or {}).get("seals") or []


def seal_name(seal):
    return norm(seal.get("name")) or ""


def match_key(table, row, doc, seal=None):
    """The key of an extraction row (`doc`: its document as a dict, or None). `seal`: the normalised seal name."""
    if table == "sheets":
        kind = doc and doc["kind"]
        if row["number"]:
            key = {"number": norm(row["number"]), "doc_kind": kind}
        elif row["title"]:
            key = {"title": norm(row["title"]), "doc_kind": kind}
        else:
            key = {"file": row["file_name"], "page": row["page"]}
    elif table == "facts":
        key = {"topic": row["topic"], "doc_kind": doc and doc["kind"], "doc_number": doc and norm(doc["number"]),
               "doc_firm": doc and norm(doc["firm"]), "condition": norm(row["condition"]), "quote": norm(row["quote"])}
    else:
        raise ValueError(f"Table {table!r} cannot be corrected")
    return {"table": table, **key, **({"seal": seal} if seal is not None else {})}


def check(table, field, value):
    """The new value as it will be stored; ValueError (a sentence for the reviewer) when it may not be corrected."""
    kinds = ALLOWED.get(table)
    if kinds is None:
        raise ValueError(f"Table {table!r} cannot be corrected (allowed: {', '.join(ALLOWED)})")
    if field not in kinds:
        raise ValueError(f"Field {field!r} of {table} cannot be corrected (allowed: {', '.join(kinds)})")
    if kinds[field] == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{field} must be a number")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    value = value.strip()
    if not value and not field.startswith("seals."):
        raise ValueError(f"{field} cannot be empty")
    return value


def apply(table, row, doc, found, version_id, ids):
    """(row, corrected): `row` with the corrections in `found` (oldest first) applied to a copy, and
    `{field: {old, new, by, at, id, reason}}` for each field that now differs from the extraction. `ids`: ids of
    this version's rows of the table."""
    out, notes, key = row, {}, None
    for c in found:
        if c.target != table:
            continue
        if c.version_id == version_id and c.row_id in ids:
            if c.row_id != row["id"]:
                continue
        else:
            key = key or match_key(table, row, doc)
            if {k: v for k, v in c.match_key.items() if k != "seal"} != key:
                continue
        if out is row:
            out = dict(row)
            if c.field.startswith("seals."):
                out["sources"] = copy.deepcopy(row["sources"])
        if c.field.startswith("seals."):
            name, field = c.match_key.get("seal", ""), c.field.split(".", 1)[1]
            for i in [i for i, s in enumerate(seals_of(row)) if seal_name(s) == name]:
                notes[f"seals[{name}].{field}"] = _note(c, seals_of(row)[i].get(field))
                seals_of(out)[i][field] = c.new_value
        else:
            notes[c.field] = _note(c, row[c.field])
            out[c.field] = c.new_value
    return out, {k: n for k, n in notes.items() if n["old"] != n["new"]}


def _note(c, old):
    return {"old": old, "new": c.new_value, "by": c.who, "at": c.created_at.isoformat(), "id": c.id, "reason": c.reason}
