"""The content of a county's settings (T2.7; B3, H4, H7, D8, I9): checking it, its hash, and the pure functions that read it. No database
code here; `app/county_settings.py` stores and serves what this module accepts.

Content is an object with up to six optional parts, described by `config/schemas/jurisdiction_settings.schema.json`:
`branding`, `codes` (adopted codes), `numbering` (record numbers), `due_days` (review due days and holidays), `emails` (subject and intro
of the email templates), `data_use` (B6: whether we may reuse the county's decisions to improve our checks; off unless agreed in writing). `check(content, ...)` returns `(errors, warnings)`, each a list of `{path, message}`: the schema, then what a schema
cannot say (real dates, overlapping editions, editions the code library knows, format tokens, colour contrast, email placeholders).
Errors refuse the save; warnings are shown and the save goes through.

Pure functions, the same everywhere they are used:
- `adopted_on(content, date)`: the edition of each code in force on a date, `{code: {edition, effective_from, effective_to, amendments_note,
  amendments_url}}`. A code with no edition in force that day is missing from the result.
- `record_number(fmt, prefix, on, seq)` / `counter_key(fmt, prefix, on)`: a number from a format; the key the sequence counter is held under
  (the number with the sequence left out, so numbers of different formats or years never share a counter).
- `numbering_for(content, permit_type_key)`: (format, prefix) to use; `DEFAULT_FORMAT` when the county set none.
- `due_date(start, days, calendar, holidays)`; `due_days_for(content, permit_type_key, round)`; `due_date_for(...)`.
- `email_override(content, template)`, `fill(text, template, context)`: safe placeholder substitution for the email templates.
"""
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from functools import lru_cache

from jsonschema import Draft202012Validator

from . import codelib, config, mailer

MAX_CONTENT_BYTES = 200_000
MAX_ERRORS = 30
SECTIONS = ("branding", "codes", "numbering", "due_days", "emails", "notifications", "data_use")
DEFAULT_FORMAT = "{type}-{yy}-{seq:4}"          # D8's recommendation: BLD-26-0001
MAX_NUMBER_LENGTH = 40                          # projects.record_number
ROUNDS = ("first_review", "resubmittal")
MIN_CONTRAST = 4.5                              # WCAG AA for normal text: the white text the interface puts on the primary colour
_SCHEMA = None


@lru_cache(maxsize=1)
def _schema():
    schema = json.loads((config.CONFIG_DIR / "schemas" / "jurisdiction_settings.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def canonical(content):
    return json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(content):
    return hashlib.sha256(canonical(content).encode("utf-8")).hexdigest()


def changed_sections(old, new):
    """The top-level parts that differ between two contents (`old` may be None)."""
    old = old or {}
    return [k for k in SECTIONS if old.get(k) != new.get(k)]


# ---------- dates ----------

def parse_date(value):
    """A `date` from "YYYY-MM-DD", or None when it is not a real calendar date."""
    try:
        return date.fromisoformat(value) if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value) else None
    except ValueError:
        return None


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    return value


# ---------- adopted codes (H4, H7) ----------

def adopted_on(content, on):
    """The editions in force on `on` (a date or datetime): `{code: {edition, effective_from, effective_to, amendments_note, amendments_url}}`.
    An edition is in force from `effective_from` to `effective_to`, both included; no end means still in force. If a content (checked ones
    never) has two editions of one code in force on a day, the one that took effect last wins."""
    day = _as_date(on).isoformat()
    found = {}
    for c in (content or {}).get("codes", []):
        if c["effective_from"] <= day and (not c.get("effective_to") or day <= c["effective_to"]):
            if c["code"] not in found or c["effective_from"] >= found[c["code"]]["effective_from"]:
                found[c["code"]] = {"edition": c["edition"], "effective_from": c["effective_from"], "effective_to": c.get("effective_to"),
                                    "amendments_note": c.get("amendments_note") or "", "amendments_url": c.get("amendments_url")}
    return dict(sorted(found.items()))


# ---------- record numbers (D8) ----------

TOKEN = re.compile(r"\{(type|yyyy|yy|mm|seq(?::(\d{1,2}))?)\}")
LITERAL = re.compile(r"[A-Za-z0-9\-_/.]*")


def parse_format(fmt):
    """(problem or None) for a number format. Needs exactly one {seq}/{seq:N} (N 1-10), only the known tokens and plain literal characters."""
    if not isinstance(fmt, str) or not fmt:
        return "The format is empty."
    seqs = [m for m in TOKEN.finditer(fmt) if m.group(1).startswith("seq")]
    if len(seqs) != 1:
        return "The format needs exactly one {seq} (or {seq:5} for five digits)."
    if seqs[0].group(2) is not None and not 1 <= int(seqs[0].group(2)) <= 10:
        return "{seq:N}: N is the number of digits, 1 to 10."
    rest = TOKEN.sub("", fmt)
    if not LITERAL.fullmatch(rest):
        return "Use only the tokens {type} {yyyy} {yy} {mm} {seq:N}, and letters, digits and - _ / . between them."
    return None


def default_prefix(permit_type_key):
    """The prefix of a permit type that has none set: the first three letters of its key, upper case (commercial_building -> COM)."""
    return re.sub(r"[^a-z0-9]", "", (permit_type_key or "").lower())[:3].upper() or "REC"


def _render(fmt, prefix, on, seq):
    on = _as_date(on)

    def one(m):
        token = m.group(1)
        if token == "type":
            return prefix
        if token == "yyyy":
            return f"{on.year:04d}"
        if token == "yy":
            return f"{on.year % 100:02d}"
        if token == "mm":
            return f"{on.month:02d}"
        width = int(m.group(2) or 1)
        return "#" if seq is None else str(seq).zfill(width)
    return TOKEN.sub(one, fmt)


def record_number(fmt, prefix, on, seq):
    """The number for sequence value `seq` (1, 2, ...): `record_number("{type}-{yyyy}-{seq:5}", "BLD", date(2026, 3, 1), 7)` is `BLD-2026-00007`."""
    return _render(fmt, prefix, on, seq)


def counter_key(fmt, prefix, on):
    """What the sequence is counted under: the number with the sequence left out (`BLD-2026-#`). A new year (when the format has one), a
    different prefix or a different format starts a new count; two permit types that print the same stem share one, so a number is never repeated."""
    return _render(fmt, prefix, on, None)


def numbering_for(content, permit_type_key):
    """(format, prefix) for a permit type: its own format and prefix if set, else the county's default format, else `DEFAULT_FORMAT`; a prefix
    not set is `default_prefix(key)`."""
    numbering = (content or {}).get("numbering") or {}
    own = (numbering.get("types") or {}).get(permit_type_key) or {}
    return (own.get("format") or numbering.get("format") or DEFAULT_FORMAT, own.get("prefix") or default_prefix(permit_type_key))


# ---------- due dates (I9) ----------

def due_date(start, days, calendar="business", holidays=()):
    """The date a review is due: `days` after `start` (the start day itself is not counted). `calendar` "calendar": every day counts;
    "business": Saturdays, Sundays and the dates in `holidays` do not. `start` is a date or datetime; the result is a date."""
    if calendar not in ("business", "calendar"):
        raise ValueError("calendar is 'business' or 'calendar'")
    if not isinstance(days, int) or isinstance(days, bool) or days < 0:
        raise ValueError("days is a whole number, 0 or more")
    day = _as_date(start)
    if calendar == "calendar":
        return day + timedelta(days=days)
    skip = {h if isinstance(h, date) else parse_date(h) for h in holidays}
    left = days
    while left > 0:
        day += timedelta(days=1)
        if day.weekday() < 5 and day not in skip:
            left -= 1
    return day


def holidays_of(content):
    return [parse_date(h["date"]) for h in ((content or {}).get("due_days") or {}).get("holidays", [])]


def due_days_for(content, permit_type_key, round_):
    """`{days, calendar}` for a permit type and round ("first_review" or "resubmittal"): the permit type's own setting, else the county's
    default, else None (the county set none)."""
    if round_ not in ROUNDS:
        raise ValueError(f"round is one of {ROUNDS}")
    due = (content or {}).get("due_days") or {}
    return ((due.get("types") or {}).get(permit_type_key) or {}).get(round_) or (due.get("default") or {}).get(round_)


def due_date_for(content, permit_type_key, round_, start):
    """The due date of a round that starts on `start`, by the county's settings (holidays included); None when no due days are set for it."""
    rule = due_days_for(content, permit_type_key, round_)
    return due_date(start, rule["days"], rule["calendar"], holidays_of(content)) if rule else None


# ---------- email overrides ----------

def email_override(content, template):
    """`{subject?, intro?}` the county set for an email template, only for templates that may be reworded; else {}."""
    if template not in mailer.OVERRIDABLE:
        return {}
    found = ((content or {}).get("emails") or {}).get(template) or {}
    return {k: v for k, v in found.items() if k in ("subject", "intro") and v}


fill = mailer.fill


# ---------- colour ----------

def _channel(v):
    v /= 255
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def contrast_with_white(color):
    """WCAG contrast ratio of white text on `color` ("#rrggbb"), 1 to 21."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    luminance = 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)
    return 1.05 / (luminance + 0.05)


# ---------- checking ----------

def _path(parts):
    return "/".join(str(p) for p in parts)


def check(content, permit_type_keys=None, current_logo=None):
    """`(errors, warnings)` for `content`, each `[{path, message}]`. `permit_type_keys`: the county's permit type keys (a setting for another
    key is a warning); `current_logo`: the logo the county has now (a save can keep it or remove it, never set another: the upload does)."""
    try:
        size = len(canonical(content))
    except (TypeError, ValueError, RecursionError):
        return [{"path": "", "message": "The settings must be plain JSON data."}], []
    if not isinstance(content, dict):
        return [{"path": "", "message": "The settings are an object."}], []
    if size > MAX_CONTENT_BYTES:
        return [{"path": "", "message": f"The settings are over {MAX_CONTENT_BYTES // 1000} KB."}], []
    found = sorted(Draft202012Validator(_schema()).iter_errors(content), key=lambda e: _path(e.absolute_path))
    if found:
        return [{"path": _path(e.absolute_path), "message": e.message} for e in found[:MAX_ERRORS]], []
    errors, warnings = [], []
    err = lambda path, message: errors.append({"path": path, "message": message})
    warn = lambda path, message: warnings.append({"path": path, "message": message})
    _check_branding(content.get("branding") or {}, current_logo, err)
    _check_codes(content.get("codes") or [], err, warn)
    _check_numbering(content.get("numbering") or {}, permit_type_keys, err, warn)
    _check_due(content.get("due_days") or {}, permit_type_keys, err, warn)
    _check_emails(content.get("emails") or {}, err)
    _check_data_use(content.get("data_use") or {}, err)
    return errors[:MAX_ERRORS], warnings[:MAX_ERRORS]


def _check_branding(branding, current_logo, err):
    color = branding.get("primary_color")
    if color and contrast_with_white(color) < MIN_CONTRAST:
        err("branding/primary_color", f"White text on {color} has a contrast of {contrast_with_white(color):.1f}:1; it must be at least {MIN_CONTRAST}:1. "
                                       "Choose a darker colour.")
    if "logo" in branding and branding["logo"] != current_logo and branding["logo"] is not None:
        err("branding/logo", "A logo can only be set by uploading it (POST /settings/logo).")


def _check_codes(codes, err, warn):
    library = codelib.editions()
    spans = {}
    for i, c in enumerate(codes):
        at = f"codes/{i}"
        start, end = parse_date(c["effective_from"]), parse_date(c.get("effective_to"))
        if start is None:
            err(f"{at}/effective_from", f"{c['effective_from']} is not a real date.")
        if c.get("effective_to") and end is None:
            err(f"{at}/effective_to", f"{c['effective_to']} is not a real date.")
        if start and end and end < start:
            err(f"{at}/effective_to", "The end date is before the start date.")
        info = library.get(c["code"])
        if info is None:
            warn(f"{at}/code", f"{c['code']} is not in the code library (codes we hold: {', '.join(sorted(library))}); it is kept as written.")
        else:
            edition = info["editions"].get(c["edition"])
            if edition is None:
                err(f"{at}/edition", f"{c['code']} {c['edition']} is not a known edition. Known: {', '.join(sorted(info['editions']))}.")
            elif not edition.get("seeded"):
                warn(f"{at}/edition", f"{c['code']} {c['edition']} is a known edition but the code library has no entries for it yet.")
        if start:
            spans.setdefault(c["code"], []).append((start, end, i))
    for code, items in spans.items():
        items.sort(key=lambda s: (s[0], s[2]))
        for (s1, e1, i1), (s2, e2, i2) in zip(items, items[1:]):
            if e1 is None or e1 >= s2:
                err(f"codes/{i2}", f"{code}: this edition starts {s2.isoformat()} while the one in line {i1 + 1} is still in force"
                                  f"{'' if e1 is None else ' until ' + e1.isoformat()}. End the earlier one first.")


def _check_format(path, fmt, err):
    problem = parse_format(fmt)
    if problem:
        err(path, problem)
        return False
    return True


def _check_numbering(numbering, keys, err, warn):
    default_ok = True
    if "format" in numbering:
        default_ok = _check_format("numbering/format", numbering["format"], err)
    for key, t in (numbering.get("types") or {}).items():
        at = f"numbering/types/{key}"
        ok = _check_format(f"{at}/format", t["format"], err) if "format" in t else default_ok
        if keys is not None and key not in keys:
            warn(at, f"{key} is not one of this county's permit types (yet).")
        fmt = t.get("format") or numbering.get("format") or DEFAULT_FORMAT
        if ok and "{type}" in fmt and not t.get("prefix"):
            warn(f"{at}/prefix", f"The format uses {{type}} but no prefix is set: {default_prefix(key)} is used.")
        if ok and len(record_number(fmt, t.get("prefix") or default_prefix(key), date(2099, 12, 31), 10 ** 9)) > MAX_NUMBER_LENGTH:
            err(at, f"Numbers from this format can be longer than {MAX_NUMBER_LENGTH} characters.")
    if default_ok and len(record_number(numbering.get("format") or DEFAULT_FORMAT, "X" * 12, date(2099, 12, 31), 10 ** 9)) > MAX_NUMBER_LENGTH:
        err("numbering/format", f"Numbers from this format can be longer than {MAX_NUMBER_LENGTH} characters.")


def _check_due(due, keys, err, warn):
    if keys is not None:
        for key in (due.get("types") or {}):
            if key not in keys:
                warn(f"due_days/types/{key}", f"{key} is not one of this county's permit types (yet).")
    seen = {}
    for i, h in enumerate(due.get("holidays", [])):
        d = parse_date(h["date"])
        if d is None:
            err(f"due_days/holidays/{i}/date", f"{h['date']} is not a real date.")
        elif d in seen:
            err(f"due_days/holidays/{i}/date", f"{h['date']} is listed twice (line {seen[d] + 1}).")
        else:
            seen[d] = i


NOTIFICATIONS = ("task_assigned", "task_due_soon", "task_overdue", "overdue_digest")


def notification_on(content, name):
    """Does the county want this staff email (T5.4)? All are on unless the county set one to false."""
    return ((content or {}).get("notifications") or {}).get(name) is not False


def improve_checks_allowed(content):
    """True only when the county has switched on reuse of its decisions to improve our checks (B6). Off by default: a county with no `data_use` is off."""
    d = (content or {}).get("data_use") or {}
    return d.get("improve_checks") is True


def _check_data_use(data_use, err):
    # Switching it on is a record of an agreement: who agreed, and when. The date cannot be in the future.
    if data_use.get("improve_checks") is True:
        if not (data_use.get("agreed_by") or "").strip():
            err("data_use/agreed_by", "Say who at the county agreed to this, in writing.")
        agreed = parse_date(data_use.get("agreed_on"))
        if agreed is None:
            err("data_use/agreed_on", "Give the date of the written agreement.")
        elif agreed > date.today():
            err("data_use/agreed_on", "The date of the agreement cannot be in the future.")


def _check_emails(emails, err):
    for name, o in emails.items():
        at = f"emails/{name}"
        offered = mailer.OVERRIDABLE.get(name)
        if offered is None:
            err(at, f"The template {name!r} cannot be reworded. Templates that can: {', '.join(sorted(mailer.OVERRIDABLE))}.")
            continue
        for field in ("subject", "intro"):
            text = o.get(field)
            if text is None:
                continue
            if re.search(r"[\x00-\x1f\x7f]", text):
                err(f"{at}/{field}", "Use one line of plain text (no line breaks or control characters).")
                continue
            if field == "subject" and not text.strip():
                err(f"{at}/{field}", "The subject is empty; leave it out to keep the default.")
            bad = [m for m in re.findall(r"\{([^{}]*)\}", text) if m not in offered]
            stray = re.sub(r"\{[a-z_]+\}", "", text)
            if bad:
                err(f"{at}/{field}", f"Unknown placeholder {{{bad[0]}}}. This template offers: {', '.join('{' + k + '}' for k in offered)}.")
            elif "{" in stray or "}" in stray:
                err(f"{at}/{field}", "A { or } that is not a placeholder. Placeholders look like {county}; nothing else is evaluated.")
