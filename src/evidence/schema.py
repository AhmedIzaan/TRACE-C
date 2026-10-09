"""Shared, JSON-safe record contract for both report roles."""
from decimal import Decimal, InvalidOperation


def validate_record(record: dict) -> None:
    if record["schema_version"] != 1 or record["status"] not in {"FOUND", "AMBIGUOUS", "ABSTAIN"}:
        raise ValueError("Unknown evidence schema/status")
    if record["engineering_verified"] is not False:
        raise ValueError("Extraction cannot mark evidence professionally verified")
    if record.get('requirement_audit', {}).get('status') == 'UNRESOLVED' and record['status'] == 'FOUND':
        raise ValueError('Incomplete requirements cannot be accepted evidence')
    context = record.get('requirement_context') or record.get('table_context')
    if context and context.get('status') == 'UNRESOLVED' and record['comparison_ready']:
        raise ValueError('Unresolved applicability must remain review-only, not comparison-ready')
    if record["status"] != "FOUND":
        if record["value"] is not None or record["unit"] is not None or not record["reason_codes"]:
            raise ValueError("Abstentions require null normalized values and a reason")
        return
    if record["role"] not in {"geotechnical", "structural"} or not record["citations"] or not isinstance(record["value"], str):
        raise ValueError("Found evidence requires a role, value and token citations")
    if record["reason_codes"]:
        raise ValueError("Found evidence cannot contain an unresolved reason")
    if record["kind"] == "bearing_pressure":
        context = record.get("applicability_context")
        if not isinstance(context, dict) or context.get("status") != "UNRESOLVED" or record["comparison_ready"]:
            raise ValueError("Bearing evidence requires unresolved, review-only applicability context")
    if record["unit"] is not None:
        try:
            if not Decimal(record["value"]).is_finite():
                raise ValueError("Nonfinite normalized value")
        except InvalidOperation as error:
            raise ValueError("Numeric evidence must use exact decimal strings") from error
    if not {c["token_id"] for c in record["citations"]}.issubset(record["source_token_ids"]):
        raise ValueError("Citation outside source token set")
