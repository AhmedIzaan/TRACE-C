"""A small JSONLogic evaluator for slot conditions (T2.1; D3). Our own, not a library: a county's rule is data it types
in, so the set of things a rule can do is kept to what a checklist needs and nothing else (no loops, no arithmetic, no
functions).

A rule is `true`, `false`, or an object with one operator:

    {"==": [a, b]}   {"!=": [a, b]}   {"in": [a, list-or-text]}   {"and": [r, ...]}   {"or": [r, ...]}   {"!": r}   {"var": "field"}

`a` and `b` are rules or literals (text, numbers, true/false/null, and, for `in`, a list of those). `var` names a field of the
form's answers (a plain name; no paths, no default). `==` and `!=` compare without converting types (`1` is not `true`, `"1"`
is not `1`). `and` and `or` take one or more rules. Truthiness for `and`, `or` and `!` is
JSONLogic's: false, null, 0, "" and [] are false.

    check(rule)        -> list of problems ([] when the rule is valid): wrong shape, unknown operator, too deep
    var_names(rule)    -> the set of field names the rule reads
    evaluate(rule, answers) -> bool (the rule must have passed `check`)
"""
import re

OPS = {"==": 2, "!=": 2, "in": 2, "and": None, "or": None, "!": 1, "var": 1}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,59}")
MAX_DEPTH = 8
MAX_ARGS = 20


def _operator(rule):
    """(operator, args as a list) of a one-operator object, else (None, why)."""
    if len(rule) != 1:
        return None, "a rule has exactly one operator"
    (op, args), = rule.items()
    if op not in OPS:
        return None, f"unknown operator {op!r} (use {', '.join(OPS)})"
    if op == "var":
        return op, [args]
    args = args if isinstance(args, list) else [args]
    want = OPS[op]
    if want is not None and len(args) != want:
        return None, f"{op!r} takes {want} argument{'s' if want != 1 else ''}"
    if want is None and not 1 <= len(args) <= MAX_ARGS:
        return None, f"{op!r} takes 1 to {MAX_ARGS} rules"
    return op, args


def check(rule, depth=0):
    """Problems with `rule` as a list of short messages (empty when it is valid)."""
    if isinstance(rule, bool) and depth == 0:
        return []
    if depth == 0 and not isinstance(rule, dict):
        return ["a condition is true, false or a rule object"]
    if depth > MAX_DEPTH:
        return [f"the rule is nested more than {MAX_DEPTH} levels deep"]
    if not isinstance(rule, dict):
        return _literal(rule)
    op, args = _operator(rule)
    if op is None:
        return [args]
    if op == "var":
        name = args[0]
        return [] if isinstance(name, str) and NAME.fullmatch(name) else ["var names one form field, e.g. {\"var\": \"new_foundations\"}"]
    problems = []
    for i, a in enumerate(args):
        if op == "in" and i == 1 and isinstance(a, list):
            problems += [] if all(isinstance(x, (str, int, float, bool)) or x is None for x in a) and len(a) <= 200 else ["a list of choices holds only text, numbers, true/false"]
        else:
            problems += check(a, depth + 1)
    return problems


def _literal(value):
    if value is None or isinstance(value, (bool, int, float)):
        return []
    if isinstance(value, str):
        return [] if len(value) <= 300 else ["a text value is over 300 characters"]
    return ["a list is allowed only as the second argument of \"in\""]


def var_names(rule):
    """The field names a (valid) rule reads."""
    if not isinstance(rule, dict):
        return set()
    op, args = _operator(rule)
    if op == "var":
        return {args[0]}
    found = set()
    for a in args or []:
        found |= var_names(a)
    return found


def _truthy(value):
    return bool(value) if not isinstance(value, (list, dict)) else len(value) > 0


def _same(a, b):
    """Equality without type conversion: true is not 1, 1 is not "1" (1 and 1.0 are equal); lists and objects compare item by item."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _value(rule, answers):
    if not isinstance(rule, dict):
        return rule
    op, args = _operator(rule)
    if op == "var":
        return answers.get(args[0])
    if op == "==":
        return _same(_value(args[0], answers), _value(args[1], answers))
    if op == "!=":
        return not _same(_value(args[0], answers), _value(args[1], answers))
    if op == "!":
        return not _truthy(_value(args[0], answers))
    if op == "in":
        needle, hay = _value(args[0], answers), _value(args[1], answers)
        if isinstance(hay, str):
            return isinstance(needle, str) and needle in hay
        return isinstance(hay, list) and any(_same(needle, h) for h in hay)
    if op == "and":
        return all(_truthy(_value(a, answers)) for a in args)
    if op == "or":
        return any(_truthy(_value(a, answers)) for a in args)
    raise ValueError(op)


def evaluate(rule, answers):
    """True or false for `rule` over the form's `answers` (a dict). A field with no answer is null."""
    return _truthy(_value(rule, answers or {}))
