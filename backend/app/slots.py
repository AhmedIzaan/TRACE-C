"""The document slots of an application (T2.3; D3, D4): which files it may upload, and which of them it must upload now.

The slots are the `slots` of the config version the application pins (`projects.config_version_id`, F8). An application that pins
none (every one made before configuration existed) uses the starter template `config.DEFAULT_TEMPLATE` from `config/templates/`,
read from the file: no slot list is written in code. Everything that needs slots asks here: the upload route, the intake report, the
file and document checks, and the `completeness` agent (through `Context.slots()`).

A slot is `{key, label, kind (drawings|report|other), multiple, help, if_missing (blocked|warning), required_if}` in the content. A
slot is required when its `required_if` (JSONLogic, `app/jsonlogic.py`, the one evaluator) is true over the application's ANSWERS:
- `projects.answers` when the application has them (made with a permit type's form), else the form columns of the project
  (`new_foundations`, `structural_work`, ...) as a dict, so older applications keep working;
- read through the config version's form (`formschema.resolve`): an answer to a field the form hides (`show_if` false) counts as not
  answered, like an empty one.

`resolve(content, answers)` is pure (no database); `slots_for(session, project)` is what callers use. Each slot comes back as
    {key, label, kind, multiple, help, if_missing, required, reason, condition, fields: [{name, label, answer, shown}]}
`condition` is the rule in plain words ("New foundations is Yes"; None for `false`); `reason` is "Required because <condition>" for a slot
that is required now (None otherwise; "Required for every submission" when the rule is `true`); `fields` are the answers the rule reads,
in form order, `shown` being the answer as a person reads it ("Yes", "Mat or slab"), for the completeness agent's evidence.
"""
import functools

from . import config, configcontent, formschema, jsonlogic
from .models import ConfigVersion
from .schemas import ProjectIn

# The project's form columns, which are its answers until it has `projects.answers`.
FORM_COLUMNS = [name for name in ProjectIn.model_fields if name not in ("jurisdiction", "permit_type", "answers")]


@functools.cache
def default_content():
    """The content of the starter template unpinned applications use. Shared: do not change it."""
    template = configcontent.templates().get(config.DEFAULT_TEMPLATE)
    if template is None:
        raise RuntimeError(f"The default template {config.DEFAULT_TEMPLATE!r} is missing or invalid in {config.CONFIG_DIR / 'templates'}")
    return template["content"]


def content_of(session, project):
    """The content the application works with: its pinned config version's, else the default template's."""
    version = session.get(ConfigVersion, project.config_version_id) if project.config_version_id else None
    return version.content if version is not None else default_content()


def answers_of(project, content):
    """The application's answers that count: `projects.answers`, else the form columns, without what the form hides."""
    raw = project.answers if project.answers is not None else {name: getattr(project, name) for name in FORM_COLUMNS}
    return formschema.resolve(content["form"], raw)[0]


# ---------- the condition in plain words ----------

def _show(value, field, ui):
    if value is True:
        return "Yes"
    if value is False:
        return "No"
    if value is None:
        return "not answered"
    labels = ((ui.get("fields") or {}).get(field) or {}).get("labels") or {}
    return str(labels.get(value, value)) if isinstance(value, str) else str(value)


def _name(field, props):
    return (props.get(field) or {}).get("title") or field


def _is_var(x):
    return isinstance(x, dict) and "var" in x


def _words(rule, props, ui, parent=None):
    """The rule as a plain phrase: {"==": [{"var": "new_foundations"}, true]} -> "New foundations is Yes"."""
    if not isinstance(rule, dict):
        return _show(rule, None, ui)
    (op, args), = rule.items()
    args = args if isinstance(args, list) else [args]
    if op == "var":
        field = args[0]
        return f"{_name(field, props)} is Yes" if (props.get(field) or {}).get("type") == "boolean" else f"{_name(field, props)} is answered"
    if op in ("and", "or"):
        text = f" {op} ".join(_words(a, props, ui, op) for a in args)
        return f"({text})" if parent and parent != op else text
    if op == "!":
        inner = args[0]
        if _is_var(inner):
            field = inner["var"]
            return f"{_name(field, props)} is No" if (props.get(field) or {}).get("type") == "boolean" else f"{_name(field, props)} is not answered"
        return f"not ({_words(inner, props, ui)})"
    a, b = args
    field = next((x["var"] for x in (a, b) if _is_var(x)), None)
    side = lambda x: _name(x["var"], props) if _is_var(x) else (_words(x, props, ui) if isinstance(x, dict) else _show(x, field, ui))
    if op == "in":
        if isinstance(b, list):
            return f"{side(a)} is one of {', '.join(_show(x, field, ui) for x in b)}"
        return f"{side(b)} contains {side(a)}"
    return f"{side(a)} {'is' if op == '==' else 'is not'} {side(b)}"


def _fields(rule, schema, ui, answers):
    props = schema.get("properties", {})
    names = jsonlogic.var_names(rule)
    ordered = [n for n in formschema.display_order(schema, ui) if n in names]
    return [{"name": n, "label": _name(n, props), "answer": answers.get(n),
             "shown": "no answer" if answers.get(n) is None else _show(answers[n], n, ui)} for n in ordered]


# ---------- the slots ----------

def resolve(content, answers):
    """The content's slots, in order, with whether each is required for `answers` (already visible answers) and why."""
    schema, ui = content["form"]["schema"], content["form"].get("ui") or {}
    props = schema.get("properties", {})
    out = []
    for slot in content["slots"]:
        rule = slot["required_if"]
        required = jsonlogic.evaluate(rule, answers)
        condition = None if rule is False else "every submission" if rule is True else _words(rule, props, ui)
        reason = None
        if required:
            reason = "Required for every submission" if rule is True else f"Required because {condition}"
        out.append({"key": slot["key"], "label": slot["label"], "kind": slot["kind"], "multiple": slot["multiple"],
                    "help": slot.get("help") or "", "if_missing": slot.get("if_missing", "blocked"), "required": required,
                    "reason": reason, "condition": condition, "fields": _fields(rule, schema, ui, answers)})
    return out


def _yes_field(rule, props):
    """The title of the one yes/no question this rule asks about (`{"var": f}` or `{"==": [{"var": f}, true]}`), else None."""
    if not isinstance(rule, dict) or len(rule) != 1:
        return None
    (op, args), = rule.items()
    if op == "==" and isinstance(args, list) and len(args) == 2 and args[1] is True and _is_var(args[0]):
        field = args[0]["var"]
    elif op == "var":
        field = args[0] if isinstance(args, list) else args
    else:
        return None
    return _name(field, props) if (props.get(field) or {}).get("type") == "boolean" else None


def public_summary(content):
    """What an applicant is told before starting (T3.1), for each slot in order: `{key, label, kind, help, requirement, reason}`. `requirement`
    is `required` (the rule is `true`), `conditional` (a rule over the answers, which are not known yet; `reason` says it in words, e.g.
    'Needed if you answer yes to "New foundations"') or `optional` (`false`). Nothing about any application."""
    out = []
    for slot, resolved in zip(content["slots"], resolve(content, {})):
        rule = slot["required_if"]
        condition = resolved["condition"] or ""
        words = condition[:1].lower() + condition[1:] if condition[1:2].islower() else condition
        field = _yes_field(rule, content["form"]["schema"].get("properties", {}))
        said = f'Needed if you answer yes to "{field}"' if field else f"Needed if {words}"
        out.append({"key": slot["key"], "label": slot["label"], "kind": slot["kind"], "help": slot.get("help") or "",
                    "requirement": "required" if rule is True else "optional" if rule is False else "conditional",
                    "reason": said if rule is not True and rule is not False else None})
    return out


def slots_for(session, project):
    """The slots of `project` (a `Project` row) with `required` and `reason` for its answers now."""
    content = content_of(session, project)
    return resolve(content, answers_of(project, content))


def find(slots, key):
    """The slot with this key, or None."""
    return next((s for s in slots if s["key"] == key), None)


def check_answers(session, project, answers):
    """Problems ([{path, message}]) with `answers` for the form `project` pins; an application that pins none has no form to check against."""
    if not project.config_version_id:
        return [{"path": "", "message": "Answers need a permit type: this application has none."}]
    return formschema.validate(content_of(session, project)["form"], answers)
