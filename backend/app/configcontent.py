"""The content of a permit type's configuration (T2.1): checking it, its hash, the starter templates, YAML in and out.
No database code here. `app/permit_config.py` stores and serves what this module accepts.

Content is `{form: {schema, ui}, slots: [{key, label, kind, multiple, required_if}], settings}`, described by the JSON Schema
`config/schemas/permit_type.schema.json`. `check(content)` returns every problem as `{path, message}` (empty: valid):
- the shape (that schema, with `jsonschema`);
- `form.schema` is itself a valid JSON Schema (draft 2020-12) and has only local `$ref`s (a county's schema never makes the
  server fetch an address);
- the form stays within the subset the renderer supports, and its `ui` hints are valid (`app/formschema.py`, T2.2);
- slot keys are unique;
- every `required_if` is a valid rule (`app/jsonlogic.py`) and each `var` in it is a field in `form.schema.properties`.

The hash `sha256(content)` is over canonical JSON (sorted keys, no spaces, UTF-8), so the same content always has the same hash;
"publishing without changes" is a hash comparison.

A YAML document (starter template, export, import) is `{key, name, description?, version?, content}`; `version` is only informational.
YAML anchors and aliases are refused (they can blow up in size) and so is anything that is not plain JSON data.
"""
import hashlib
import json
import logging
import re

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from . import config, formschema, jsonlogic

log = logging.getLogger("configcontent")

MAX_CONTENT_BYTES = 500_000
MAX_YAML_BYTES = 500_000
MAX_ERRORS = 30
KEY = r"[a-z][a-z0-9_]{1,59}"
_SCHEMA = None


def blank():
    """The content of a new permit type made without a template."""
    return {"form": {"schema": {"type": "object", "properties": {}}, "ui": {}}, "slots": [], "settings": {}}


def _content_schema():
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads((config.CONFIG_DIR / "schemas" / "permit_type.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(_SCHEMA)
    return _SCHEMA


def _path(parts):
    return "/".join(str(p) for p in parts)


def _refs(node, at=()):
    """(path, value) of every `$ref` / `$dynamicRef` that is not local."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("$ref", "$dynamicRef") and not (isinstance(v, str) and v.startswith("#")):
                yield _path(at + (k,)), v
            else:
                yield from _refs(v, at + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _refs(v, at + (i,))


def check(content, *, workflow_queues=None):
    """Every problem with `content` as [{path, message}] (empty when valid)."""
    try:
        size = len(canonical(content))
    except (TypeError, ValueError, RecursionError):
        return [{"path": "", "message": "The content must be plain JSON data (objects, lists, text, numbers, true/false, null)."}]
    if size > MAX_CONTENT_BYTES:
        return [{"path": "", "message": f"The content is over {MAX_CONTENT_BYTES // 1000} KB."}]
    errors = sorted(Draft202012Validator(_content_schema()).iter_errors(content), key=lambda e: _path(e.absolute_path))
    if errors:
        return [{"path": _path(e.absolute_path), "message": e.message} for e in errors[:MAX_ERRORS]]
    problems = []
    form = content["form"]["schema"]
    try:
        Draft202012Validator.check_schema(form)
    except SchemaError as e:
        problems.append({"path": _path(("form", "schema") + tuple(e.absolute_path)), "message": f"Not a valid JSON Schema: {e.message}"})
    problems += [{"path": _path(("form", "schema")) + "/" + p, "message": f"Only local references (\"#/...\") are allowed, not {v!r}."} for p, v in _refs(form)]
    props = form.get("properties", {})
    if not isinstance(props, dict):
        props = {}
        problems.append({"path": "form/schema/properties", "message": "properties must be an object of fields."})
    if not problems:
        problems += formschema.check(content["form"])       # the subset of JSON Schema forms may use, and the ui hints (T2.2)
    seen = set()
    for i, slot in enumerate(content["slots"]):
        if slot["key"] in seen:
            problems.append({"path": f"slots/{i}/key", "message": f"The key {slot['key']!r} is used twice."})
        seen.add(slot["key"])
        rule = slot["required_if"]
        for message in jsonlogic.check(rule):
            problems.append({"path": f"slots/{i}/required_if", "message": message})
        if not jsonlogic.check(rule):
            for name in sorted(jsonlogic.var_names(rule) - set(props)):
                problems.append({"path": f"slots/{i}/required_if", "message": f"The condition reads {name!r}, which is not a field of the form."})
    problems += workflow_problems((content.get("settings") or {}).get("workflow"), queues=workflow_queues, fields=props)
    return problems[:MAX_ERRORS]


def workflow_problems(setting, *, queues=None, fields=()):
    """Check either the starter overrides or the edited graph stored in a configuration."""
    if setting is None:
        return []
    from . import workflow          # here: workflow imports the agents, which configuration does not otherwise need
    if not isinstance(setting, dict) or set(setting) - {"template", "agents", "queues", "graph"}:
        return [{"path": "settings/workflow", "message": "Use a starter with settings or an edited workflow graph."}]
    if "graph" in setting:
        from . import workflow_editor
        if set(setting) != {"template", "graph"}:
            return [{"path": "settings/workflow", "message": "An edited graph needs its starter and contains its own checks and queues."}]
        return workflow_editor.problems(setting["graph"], setting["template"], queues, fields)
    for part in ("agents", "queues"):
        if part in setting and not isinstance(setting[part], dict):
            return [{"path": f"settings/workflow/{part}", "message": f"{part} must be an object."}]
    if any(not isinstance(v, bool) for v in (setting.get("agents") or {}).values()):
        return [{"path": "settings/workflow/agents", "message": "Each agent is true (on) or false (off)."}]
    _, errors = workflow.effective(setting.get("template") or workflow.DEFAULT_TEMPLATE, setting)
    return [{"path": "settings/workflow", "message": m} for m in errors]


def canonical(content):
    """Canonical JSON text: sorted keys, no spaces."""
    return json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256(content):
    return hashlib.sha256(canonical(content).encode("utf-8")).hexdigest()


# ---------- YAML documents ----------

def parse_yaml(text):
    """The data in YAML `text`, or ValueError with a message for the person who wrote it."""
    if len(text.encode("utf-8")) > MAX_YAML_BYTES:
        raise ValueError(f"The file is over {MAX_YAML_BYTES // 1000} KB.")
    try:
        if any(isinstance(e, yaml.AliasEvent) for e in yaml.parse(text, Loader=yaml.SafeLoader)):
            raise ValueError("YAML anchors and aliases (& and *) are not allowed.")
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"This is not valid YAML: {str(e).splitlines()[0] if str(e) else 'parse error'}")
    try:
        json.dumps(doc, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise ValueError("The file must hold plain data only (text, numbers, true/false, lists, objects; no dates or special tags).")
    return doc


def document(text):
    """{key, name, description, content} from a YAML document (the export format). ValueError when the document is wrong; the
    content is not checked here (`check` does that, with paths)."""
    doc = parse_yaml(text)
    if not isinstance(doc, dict):
        raise ValueError("The file must be an object with key, name and content.")
    extra = set(doc) - {"key", "name", "description", "version", "content"}
    if extra:
        raise ValueError(f"Unknown top-level field: {', '.join(sorted(extra))}.")
    key, name = doc.get("key"), doc.get("name")
    if not isinstance(key, str) or not re.fullmatch(KEY, key):
        raise ValueError("`key` is 2-60 characters: lower-case letters, digits and underscores, starting with a letter.")
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 200:
        raise ValueError("`name` is the permit type's name (up to 200 characters).")
    if not isinstance(doc.get("content"), dict):
        raise ValueError("`content` (form, slots, settings) is missing.")
    description = doc.get("description")
    return {"key": key, "name": name.strip(), "description": description if isinstance(description, str) else "", "content": doc["content"]}


def export_yaml(key, name, number, content):
    return yaml.safe_dump({"key": key, "name": name, "version": number, "content": content}, sort_keys=False, allow_unicode=True,
                          default_flow_style=False, width=110)


# ---------- starter templates ----------

def templates():
    """{key: {key, name, description, content}} for each `config/templates/*.yaml`, in key order. A file that is not valid is
    skipped and logged (test34 checks that none is)."""
    out = {}
    for path in sorted((config.CONFIG_DIR / "templates").glob("*.yaml")):
        try:
            doc = document(path.read_text(encoding="utf-8"))
            if doc["key"] != path.stem:
                raise ValueError(f"key {doc['key']!r} differs from the file name")
            problems = check(doc["content"])
            if problems:
                raise ValueError(f"{problems[0]['path']}: {problems[0]['message']}")
            out[doc["key"]] = doc
        except Exception as e:      # a bad template must not take the others down
            log.error("template %s skipped: %s", path.name, e)
    return out
