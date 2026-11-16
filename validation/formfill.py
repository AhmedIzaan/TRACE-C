"""A valid answer set for a permit type's form, built from its JSON schema (tests only): every field gets a plain value of its type."""


def value(prop):
    if "enum" in prop:
        return prop["enum"][0]
    if "const" in prop:
        return prop["const"]
    kind = prop.get("type")
    if isinstance(kind, list):
        kind = next(k for k in kind if k != "null")
    if kind == "object":
        return {k: value(v) for k, v in prop.get("properties", {}).items()}
    if kind == "array":
        return [value(prop["items"])] * max(1, prop.get("minItems", 1)) if "items" in prop else []
    if kind == "boolean":
        return True
    if kind in ("integer", "number"):
        return max(prop.get("minimum", 1), 1)
    fmt = prop.get("format")
    if fmt == "email":
        return "test@example.com"
    if fmt == "date":
        return "2026-11-15"
    if prop.get("pattern"):
        return None
    return "Test value"[: prop.get("maxLength", 50)]


def answers(form):
    out = {k: value(v) for k, v in form["schema"].get("properties", {}).items()}
    return {k: v for k, v in out.items() if v is not None}
