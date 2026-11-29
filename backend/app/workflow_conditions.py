"""Evaluate check applicability from the application's pinned form."""

from . import jsonlogic, slots


def targets(graph):
    """Map each gated check's step ID to its condition ID in a validated graph."""
    conditions = {node["id"] for node in graph["nodes"] if node["type"] == "condition"}
    return {edge["to"]: edge["from"] for edge in graph["edges"] if edge["from"] in conditions}


def outcomes(session, project, graph):
    """Record a result per condition. An unanswered field keeps the check active."""
    rules = {node["id"]: node["rule"] for node in graph["nodes"] if node["type"] == "condition"}
    if not rules:
        return {}
    answers = slots.answers_of(project, slots.content_of(session, project))
    results = {}
    for step_id, rule in rules.items():
        missing = sorted(key for key in jsonlogic.var_names(rule) if answers.get(key) is None)
        if missing:
            results[step_id] = {"outcome": "unavailable", "missing_fields": missing}
        else:
            results[step_id] = {"outcome": "matched" if jsonlogic.evaluate(rule, answers) else "not_matched"}
    return results
