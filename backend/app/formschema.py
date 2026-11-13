"""Application forms (T2.2; D2): the JSON Schema subset a form may use, its display hints (`ui`), and the one function that checks
answers. No database code. `configcontent.check` calls `check()` when a permit type's content is saved; applications (step 3) call
`validate()` with the form of the version they pin. The same rules, line for line, are in `frontend/lib/forms.ts` (the renderer's
checks); `validation/forms_parity.json` holds cases both run, so the two cannot drift (test35).

THE SUBSET (anything else is refused with its path): `form.schema` is an object with `properties` (and optionally `required`, `title`,
`description`). Property names are plain names (`[A-Za-z_][A-Za-z0-9_]*`). A property is one of:
  string    title description default enum format(date|email) minLength maxLength pattern   (widgets: text textarea; enum: select radio; date)
  number    title description default minimum maximum        integer: the same, whole numbers   (widget: text, shown as a number box)
  boolean   title description default                          (widgets: checkbox toggle radio = Yes/No)
  array     title description default minItems maxItems, items {type: string, enum: [...]}  (a list of choices; checkboxes)
  object    title description properties required            a group: one level only, its properties are the types above
`ui` = {order: [names], sections: [{title, description?, fields: [names]}], fields: {<name or group.name>: {widget, help, placeholder,
show_if, labels}}}. `show_if` is JSONLogic (`app/jsonlogic.py`) over the answers; it may read only fields that come EARLIER in the
form (display order), so a follow-up appears after the question it depends on and conditions cannot loop. A group's children are
conditioned on top-level fields that come before the group (their answers are not readable by conditions).

ANSWERS: an answer that is null, "" or [] counts as not answered. A field whose `show_if` is false (or whose group is hidden) is hidden:
it is dropped from the answers and is never required. What is left is checked, field by field, with `jsonschema`; the first failing rule of
a field is reported, as `{path, message}` (path "a" or "group/child" or "tags/1"; messages are plain sentences, the same in the browser).
`required` means answered (a required yes/no is answered when it is true or false). A string with no `maxLength` is limited to MAX_TEXT.

    check(form)                -> [{path, message}] problems with a form (empty: valid); paths start "form/schema" or "form/ui"
    layout(form)               -> [{title, description, fields}] the sections in display order
    resolve(form, answers)     -> (visible answers, shown paths in display order)
    validate(form, answers)    -> [{path, message}] problems with the answers (empty: valid)
"""
import datetime
import re

from jsonschema import Draft202012Validator, FormatChecker, ValidationError, validators

from . import jsonlogic

MAX_TEXT = 10_000
MAX_FIELDS = 100            # top-level properties
MAX_GROUP_FIELDS = 50
MAX_CHOICES = 100
MAX_SECTIONS = 30
MAX_ANSWER_BYTES = 200_000
NAME = jsonlogic.NAME
TYPES = ("string", "number", "integer", "boolean", "array", "object")
_COMMON = {"type", "title", "description", "default"}
KEYWORDS = {
    "string": _COMMON | {"enum", "format", "minLength", "maxLength", "pattern"},
    "number": _COMMON | {"minimum", "maximum"},
    "integer": _COMMON | {"minimum", "maximum"},
    "boolean": _COMMON,
    "array": _COMMON | {"items", "minItems", "maxItems"},
    "object": {"type", "title", "description", "properties", "required"},
}
ROOT_KEYWORDS = {"type", "title", "description", "properties", "required"}
UI_KEYS = {"order", "sections", "fields"}
FIELD_UI_KEYS = {"widget", "help", "placeholder", "show_if", "labels"}
SECTION_KEYS = {"title", "description", "fields"}
FORMATS = ("date", "email")
# Which widgets fit which field; the first is the default.
WIDGETS = {"text": ("text", "textarea"), "enum": ("select", "radio"), "date": ("date",), "number": ("text",),
           "boolean": ("checkbox", "toggle", "radio"), "choices": ("checkbox",)}
# Escapes allowed in a `pattern` (the same in Python and JavaScript); anything else after a backslash is refused.
_ESCAPES = re.compile(r"\\[dDwWsS.\-/\\\[\](){}*+?|^$]")

_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EMAIL = re.compile(r"[^@ \t\r\n]+@[^@ \t\r\n]+\.[^@ \t\r\n]+")


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _n(x):
    """A number as the browser prints it (1.0 is "1")."""
    return str(int(x)) if isinstance(x, float) and x.is_integer() else str(x)


def kind(spec):
    """How a field is shown: text, enum, date, number, boolean, choices (a list of options) or group."""
    t = spec.get("type")
    if t == "string":
        return "date" if spec.get("format") == "date" else "enum" if "enum" in spec else "text"
    return {"number": "number", "integer": "number", "boolean": "boolean", "array": "choices", "object": "group"}[t]


def widgets(spec):
    return WIDGETS.get(kind(spec), ())


# ---------- checking a form ----------

def check(form):
    """Problems with `form` ({schema, ui}) as [{path, message}]. Assumes `form.schema` is already a valid JSON Schema."""
    problems = []
    schema, ui = form["schema"], form["ui"]
    _check_schema(schema, problems)
    if not problems:
        _check_ui(schema, ui, problems)
    return problems


def _add(problems, parts, message):
    problems.append({"path": "/".join(str(p) for p in parts), "message": message})


def _keys(spec, allowed, at, problems):
    for key in spec:
        if key not in allowed:
            _add(problems, at + [key], f"{key!r} is not supported in forms. This field accepts: {', '.join(sorted(allowed))}.")


def _text(spec, key, limit, at, problems):
    if key in spec and not (isinstance(spec[key], str) and len(spec[key]) <= limit):
        _add(problems, at + [key], f"{key} must be text of up to {limit} characters.")


def _int_between(spec, key, low, high, at, problems):
    v = spec.get(key)
    if key in spec and not (_is_int(v) and low <= v <= high):
        _add(problems, at + [key], f"{key} must be a whole number from {low} to {high}.")
        return None
    return v


def _choices(values, at, problems, what="enum"):
    if not (isinstance(values, list) and 1 <= len(values) <= MAX_CHOICES and all(isinstance(v, str) and 1 <= len(v) <= 200 for v in values)
            and len(set(values)) == len(values)):
        _add(problems, at, f"{what} must be a list of 1 to {MAX_CHOICES} different texts (each up to 200 characters).")
        return False
    return True


def _check_schema(schema, problems):
    at = ["form", "schema"]
    _keys(schema, ROOT_KEYWORDS, at, problems)
    if schema.get("type") != "object":
        _add(problems, at + ["type"], 'The form schema must have "type": "object".')
    _text(schema, "title", 300, at, problems)
    _text(schema, "description", 1000, at, problems)
    props = schema.get("properties")
    if not isinstance(props, dict):
        _add(problems, at + ["properties"], "properties must be an object with one entry per question.")
        return
    _fields(schema, props, at, problems, group=False)


def _fields(owner, props, at, problems, group):
    if len(props) > (MAX_GROUP_FIELDS if group else MAX_FIELDS):
        _add(problems, at + ["properties"], f"A form has at most {MAX_GROUP_FIELDS if group else MAX_FIELDS} {'fields in a group' if group else 'top-level fields'}.")
    for name, spec in props.items():
        here = at + ["properties", name]
        if not NAME.fullmatch(name):
            _add(problems, here, "A field name is letters, digits and underscores, starting with a letter or underscore (up to 60).")
        if not isinstance(spec, dict) or spec.get("type") not in TYPES:
            _add(problems, here + ["type"], f"Every field has a \"type\": one of {', '.join(TYPES)}.")
            continue
        _check_field(spec, here, problems, group)
    required = owner.get("required", [])
    if not (isinstance(required, list) and all(isinstance(r, str) and r in props for r in required) and len(set(required)) == len(required)):
        _add(problems, at + ["required"], "required lists field names of this form, each once.")


def _check_field(spec, at, problems, in_group):
    t = spec["type"]
    _keys(spec, KEYWORDS[t], at, problems)
    _text(spec, "title", 300, at, problems)
    _text(spec, "description", 1000, at, problems)
    if t == "object":
        if in_group:
            _add(problems, at + ["type"], "A group cannot contain another group (one level only).")
        elif not isinstance(spec.get("properties"), dict) or not spec["properties"]:
            _add(problems, at + ["properties"], "A group needs properties.")
        else:
            _fields(spec, spec["properties"], at, problems, group=True)
        return
    if t == "string":
        if "enum" in spec:
            _choices(spec["enum"], at + ["enum"], problems)
        if "format" in spec and spec["format"] not in FORMATS:
            _add(problems, at + ["format"], f"format must be one of {', '.join(FORMATS)}.")
        if "enum" in spec and "format" in spec:
            _add(problems, at + ["format"], "A field with a list of options cannot also have a format.")
        low = _int_between(spec, "minLength", 0, MAX_TEXT, at, problems)
        high = _int_between(spec, "maxLength", 0, MAX_TEXT, at, problems)
        if low is not None and high is not None and low > high:
            _add(problems, at + ["minLength"], "minLength is more than maxLength.")
        if "pattern" in spec:
            _check_pattern(spec, at, problems)
    elif t in ("number", "integer"):
        for key in ("minimum", "maximum"):
            if key in spec and not _is_num(spec[key]):
                _add(problems, at + [key], f"{key} must be a number.")
        if _is_num(spec.get("minimum")) and _is_num(spec.get("maximum")) and spec["minimum"] > spec["maximum"]:
            _add(problems, at + ["minimum"], "minimum is more than maximum.")
    elif t == "array":
        items = spec.get("items")
        if not isinstance(items, dict) or items.get("type") != "string" or not isinstance(items.get("enum"), list):
            _add(problems, at + ["items"], 'A list field is a list of choices: "items": {"type": "string", "enum": [...]}.')
            options = None
        else:
            _keys(items, {"type", "enum"}, at + ["items"], problems)
            options = len(items["enum"]) if _choices(items["enum"], at + ["items", "enum"], problems) else None
        top = options or MAX_CHOICES
        low = _int_between(spec, "minItems", 0, top, at, problems)
        high = _int_between(spec, "maxItems", 0, top, at, problems)
        if low is not None and high is not None and low > high:
            _add(problems, at + ["minItems"], "minItems is more than maxItems.")
    if "default" in spec and spec["default"] is not None:
        try:
            bad = _field_errors(spec, spec["default"], "default")
        except Exception:       # a spec that is broken in another way is reported by its own checks
            bad = []
        if bad:
            _add(problems, at + ["default"], f"The default does not satisfy the field's own rules: {bad[0]['message']}")


def _check_pattern(spec, at, problems):
    p = spec["pattern"]
    path = at + ["pattern"]
    if not (isinstance(p, str) and 1 <= len(p) <= 200):
        return _add(problems, path, "pattern must be text of 1 to 200 characters.")
    if any(not _ESCAPES.fullmatch(m) for m in re.findall(r"\\.?", p)):
        return _add(problems, path, "pattern may only escape these after a backslash: d D w W s S . - / \\ [ ] ( ) { } * + ? | ^ $.")
    if "(?" in p or re.search(r"\)[*+?{]", p):
        return _add(problems, path, "pattern cannot use look-arounds, named groups or a repeated group.")
    try:
        re.compile(p, re.ASCII)
    except re.error as e:
        return _add(problems, path, f"pattern is not a valid regular expression: {e}.")
    if not (_is_int(spec.get("maxLength")) and spec["maxLength"] <= 1000):
        _add(problems, at + ["maxLength"], "A field with a pattern needs a maxLength of at most 1000.")


def display_order(schema, ui):
    """Top-level field names in the order they are shown: sections first, then the rest (`order`, else schema order)."""
    props = list(schema["properties"])
    order = [n for n in ui.get("order", []) if n in props]
    rest = order + [n for n in props if n not in order]
    listed = [n for s in ui.get("sections", []) for n in s.get("fields", [])]
    return listed + [n for n in rest if n not in listed]


def layout(form):
    schema, ui = form["schema"], form.get("ui") or {}
    names = display_order(schema, ui)
    sections = [{"title": s["title"], "description": s.get("description"), "fields": list(s["fields"])} for s in ui.get("sections", [])]
    listed = {n for s in sections for n in s["fields"]}
    rest = [n for n in names if n not in listed]
    if rest:
        sections.append({"title": None, "description": None, "fields": rest})
    return sections


def _check_ui(schema, ui, problems):
    at = ["form", "ui"]
    props = schema["properties"]
    _keys(ui, UI_KEYS, at, problems)
    order = ui.get("order", [])
    if not (isinstance(order, list) and all(isinstance(n, str) and n in props for n in order) and len(set(order)) == len(order)):
        _add(problems, at + ["order"], "order lists the form's field names, each once.")
        return
    sections = ui.get("sections", [])
    listed = []
    if not (isinstance(sections, list) and len(sections) <= MAX_SECTIONS):
        _add(problems, at + ["sections"], f"sections is a list of up to {MAX_SECTIONS} sections.")
        return
    for i, s in enumerate(sections):
        here = at + ["sections", i]
        if not isinstance(s, dict):
            _add(problems, here, "A section is an object with a title and fields.")
            return
        _keys(s, SECTION_KEYS, here, problems)
        if not (isinstance(s.get("title"), str) and 1 <= len(s["title"]) <= 200):
            _add(problems, here + ["title"], "A section needs a title (up to 200 characters).")
        _text(s, "description", 1000, here, problems)
        names = s.get("fields")
        if not (isinstance(names, list) and names and all(isinstance(n, str) and n in props for n in names)):
            _add(problems, here + ["fields"], "fields lists one or more field names of this form.")
            return
        for n in names:
            if n in listed:
                _add(problems, here + ["fields"], f"{n!r} is in more than one section.")
            listed.append(n)
    if problems:
        return
    shown_order = display_order(schema, ui)
    fields = ui.get("fields", {})
    if not isinstance(fields, dict):
        return _add(problems, at + ["fields"], "fields is an object with one entry per field.")
    for path, hints in fields.items():
        here = at + ["fields", path]
        spec = _spec_at(schema, path)
        if spec is None:
            _add(problems, here, f"{path!r} is not a field of the form (a group's field is written group.field).")
            continue
        if not isinstance(hints, dict):
            _add(problems, here, "The hints for a field are an object.")
            continue
        _check_hints(spec, hints, path, here, shown_order, problems)


def _spec_at(schema, path):
    if not isinstance(path, str):
        return None
    head, _, tail = path.partition(".")
    spec = schema["properties"].get(head)
    if spec is None or not tail:
        return spec
    return spec.get("properties", {}).get(tail) if spec.get("type") == "object" else None


def _check_hints(spec, hints, path, at, shown_order, problems):
    _keys(hints, FIELD_UI_KEYS, at, problems)
    k = kind(spec)
    _text(hints, "help", 500, at, problems)
    if "placeholder" in hints:
        _text(hints, "placeholder", 200, at, problems)
        if k not in ("text", "enum", "date", "number"):
            _add(problems, at + ["placeholder"], "Only text, date, number and select fields have a placeholder.")
    if "widget" in hints:
        allowed = widgets(spec)
        if hints["widget"] not in allowed:
            _add(problems, at + ["widget"], f"This field's widget is one of: {', '.join(allowed) if allowed else 'none (a group has no widget)'}.")
    if "labels" in hints:
        options = spec.get("enum") if spec.get("type") == "string" else spec.get("items", {}).get("enum") if spec.get("type") == "array" else None
        labels = hints["labels"]
        if options is None:
            _add(problems, at + ["labels"], "Only fields with a list of options have labels.")
        elif not (isinstance(labels, dict) and all(key in options and isinstance(v, str) and 1 <= len(v) <= 200 for key, v in labels.items())):
            _add(problems, at + ["labels"], "labels maps some of the field's options to their display text.")
    if "show_if" in hints:
        _check_show_if(hints["show_if"], path, at + ["show_if"], shown_order, spec, problems)


def _check_show_if(rule, path, at, shown_order, spec, problems):
    head = path.partition(".")[0]
    bad = jsonlogic.check(rule)
    for message in bad:
        _add(problems, at, message)
    if bad:
        return
    before = shown_order[:shown_order.index(head)]
    for name in sorted(jsonlogic.var_names(rule)):
        if name == head:
            _add(problems, at, f"{path!r} cannot depend on itself.")
        elif name not in before:
            _add(problems, at, f"The condition reads {name!r}, which is not a field that comes before {head!r} in the form "
                               "(a follow-up question must come after the question it depends on).")


# ---------- answering ----------

def _is_date(v):
    if not isinstance(v, str) or not _DATE.fullmatch(v):
        return False
    try:
        datetime.date(int(v[:4]), int(v[5:7]), int(v[8:10]))
        return True
    except ValueError:
        return False


_FORMATS = FormatChecker(formats=())
_FORMATS.checks("date")(lambda v: not isinstance(v, str) or _is_date(v))
_FORMATS.checks("email")(lambda v: not isinstance(v, str) or (len(v) <= 254 and _EMAIL.fullmatch(v) is not None))


def _pattern(validator, pattern, instance, schema):
    if isinstance(instance, str) and not re.search(pattern, instance, re.ASCII):
        yield ValidationError(f"{instance!r} does not match {pattern!r}")


_Validator = validators.extend(Draft202012Validator, {"pattern": _pattern})
_RANK = {k: i for i, k in enumerate(("type", "enum", "format", "minLength", "maxLength", "pattern", "minimum", "maximum", "minItems",
                                     "maxItems", "uniqueItems"))}
_TYPE_MESSAGE = {"string": "Must be text.", "number": "Must be a number.", "integer": "Must be a whole number.",
                 "boolean": "Must be yes or no.", "array": "Must be a list of choices.", "object": "Must be a group of answers."}


def _runtime(spec):
    """The field's schema as the validator runs it: no display keys, texts limited, choices not repeated."""
    out = {k: v for k, v in spec.items() if k not in ("title", "description", "default", "required", "properties")}
    if spec["type"] == "string":
        out.setdefault("maxLength", MAX_TEXT)
    if spec["type"] == "array":
        out["uniqueItems"] = True
    return out


def _message(e, item):
    v, want = e.validator, e.validator_value
    if v == "type":
        return _TYPE_MESSAGE[want]
    if v == "enum":
        return "Choose only from the listed options." if item else "Choose one of the listed options."
    return {
        "format": lambda: "Enter a date as YYYY-MM-DD, for example 2026-03-31." if want == "date" else "Enter an email address, like name@example.com.",
        "minLength": lambda: f"Use at least {_n(want)} characters.",
        "maxLength": lambda: f"Use at most {_n(want)} characters.",
        "pattern": lambda: "Does not match the expected format.",
        "minimum": lambda: f"Must be at least {_n(want)}.",
        "maximum": lambda: f"Must be at most {_n(want)}.",
        "minItems": lambda: f"Choose at least {_n(want)}.",
        "maxItems": lambda: f"Choose at most {_n(want)}.",
        "uniqueItems": lambda: "Each option can be chosen only once.",
    }.get(v, lambda: "Not valid.")()


def _field_errors(spec, value, path):
    """[{path, message}] for one answer: the first failing rule of the field, then of each chosen option."""
    best = {}
    for e in _Validator(_runtime(spec), format_checker=_FORMATS).iter_errors(value):
        p = tuple(e.absolute_path)
        rank = _RANK.get(e.validator, len(_RANK))
        if p not in best or rank < best[p][0]:
            best[p] = (rank, e)
    return [{"path": path + "".join(f"/{i}" for i in p), "message": _message(e, bool(p))}
            for p, (_, e) in sorted(best.items(), key=lambda kv: (len(kv[0]), kv[0]))]


def _empty(v):
    return v is None or v == "" or (isinstance(v, list) and len(v) == 0)


def _clean(answers):
    out = {}
    for name, v in answers.items():
        if isinstance(v, dict):
            v = {k: x for k, x in v.items() if not _empty(x)}
        if not _empty(v):
            out[name] = v
    return out


def _hint(ui, path, key):
    h = (ui.get("fields") or {}).get(path)
    return h.get(key) if isinstance(h, dict) else None


def resolve(form, answers):
    """(visible answers, shown paths): the answers that count, with hidden fields (and empty values) removed, and every field that is
    on screen for them, in display order (a group is "g", its fields "g/f")."""
    schema, ui = form["schema"], form.get("ui") or {}
    props = schema["properties"]
    given = _clean(answers)
    visible, shown = {}, []
    for name in display_order(schema, ui):
        rule = _hint(ui, name, "show_if")
        if rule is not None and not jsonlogic.evaluate(rule, visible):
            continue
        shown.append(name)
        spec = props[name]
        if spec["type"] != "object":
            if name in given:
                visible[name] = given[name]
            continue
        mine = given.get(name)
        if mine is not None and not isinstance(mine, dict):
            visible[name] = mine
            continue
        mine, kept = mine or {}, {}
        for child in spec["properties"]:
            rule = _hint(ui, f"{name}.{child}", "show_if")
            if rule is not None and not jsonlogic.evaluate(rule, visible):
                continue
            shown.append(f"{name}/{child}")
            if child in mine:
                kept[child] = mine[child]
        visible[name] = kept
    return visible, shown


def validate(form, answers):
    """Problems with `answers` for `form` as [{path, message}] (empty: the answers are good). `form.schema` and `form.ui` must have passed `check`."""
    if not isinstance(answers, dict):
        return [{"path": "", "message": "The answers must be an object of field: answer."}]
    schema = form["schema"]
    props = schema["properties"]
    errors = []
    for name in sorted(answers):
        if name not in props:
            errors.append({"path": name, "message": "Not a field of this form."})
        elif props[name]["type"] == "object" and isinstance(answers[name], dict):
            errors += [{"path": f"{name}/{c}", "message": "Not a field of this form."} for c in sorted(answers[name]) if c not in props[name]["properties"]]
    visible, shown = resolve(form, answers)
    required = set(schema.get("required", []))
    for path in shown:
        name, _, child = path.partition("/")
        spec = props[name] if not child else props[name]["properties"][child]
        parent = visible if not child else visible[name]
        if spec["type"] == "object":
            if not isinstance(visible.get(name), dict):
                errors.append({"path": path, "message": _TYPE_MESSAGE["object"]})
            continue
        if not isinstance(parent, dict):
            continue
        key = child or name
        wanted = key in (required if not child else set(props[name].get("required", [])))
        if key not in parent:
            if wanted:
                errors.append({"path": path, "message": "This field is required."})
        else:
            errors += _field_errors(spec, parent[key], path)
    return errors
