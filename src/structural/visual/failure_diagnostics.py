"""Allowlisted, content-free failure telemetry; never serialize SDK exceptions."""
import math
import os
import re
from .coordinates import validate_coordinate_failure

STAGES = {'AUTHORIZATION', 'SOURCE_VALIDATION', 'CREDENTIALS', 'SDK_IMPORT',
          'REQUEST_PREPARATION', 'SDK_INITIALIZATION', 'PROVIDER_CALL',
          'RESPONSE_ADAPTATION', 'LOCAL_VALIDATION', 'WORKER_LIMIT'}
STATUSES = {'INVALID_ARGUMENT', 'UNAUTHENTICATED', 'PERMISSION_DENIED', 'NOT_FOUND',
            'RESOURCE_EXHAUSTED', 'INTERNAL', 'UNAVAILABLE', 'DEADLINE_EXCEEDED',
            'FAILED_PRECONDITION', 'RATE_LIMITED', 'UNKNOWN'}
EXCEPTIONS = {'ClientError', 'ServerError', 'APIError', 'ReadTimeout', 'ConnectTimeout',
              'WriteTimeout', 'PoolTimeout', 'TimeoutException', 'TimeoutError',
              'ConnectError', 'ReadError', 'WriteError', 'RemoteProtocolError',
              'JSONDecodeError', 'ValidationError', 'ValueError', 'MemoryError',
              'ImportError', 'ProviderFailure', 'BudgetExceeded', 'RuntimeError', 'TypeError', 'InvalidResponse', 'OTHER'}
VALIDATIONS = {'DUPLICATE_JSON_KEY', 'NONFINITE_JSON', 'INVALID_JSON', 'INVALID_SCHEMA',
              'RESPONSE_SIZE_LIMIT', 'OBSERVATION_LIMIT', 'INVALID_TEXT', 'INVALID_REFERENCES',
              'INVALID_SCHEMA_OR_FABRICATED_IDENTITY', 'QUANTITY_OR_UNIT_NOT_VISIBLE_IN_PROPOSED_TEXT',
              'CONDITION_NOT_VISIBLE_IN_PROPOSED_TEXT', 'INVALID_COORDINATES', 'OUT_OF_CROP',
              'OUT_OF_PAGE', 'FABRICATED_OR_MISMATCHED_SOURCE_REFERENCE', 'CITATION_LOCATION_MISMATCH',
              'INVALID_PROVIDER_METADATA'}

VIOLATION_STATES = {'NOT_PROVIDED', 'PRESENT_ALLOWLISTED', 'PRESENT_UNRECOGNIZED'}
VIOLATION_REASONS = {'INVALID_VALUE', 'INVALID_FORMAT', 'MISSING_REQUIRED_FIELD',
                     'FIELD_NOT_SUPPORTED', 'UNSUPPORTED_FIELD', 'INVALID_PARAMETER'}
FIELD_ALIASES = {'generation_config': 'generationConfig', 'response_json_schema': 'responseJsonSchema',
    'response_schema': 'responseSchema', 'response_mime_type': 'responseMimeType',
    'max_output_tokens': 'maxOutputTokens', 'candidate_count': 'candidateCount',
    'inline_data': 'inlineData', 'mime_type': 'mimeType', 'system_instruction': 'systemInstruction',
    'min_items': 'minItems', 'max_items': 'maxItems', 'additional_properties': 'additionalProperties',
    'max_length': 'maxLength'}


def allowed_field_paths():
    """Finite paths from the request contract, never provider-supplied text."""
    paths = {'model', 'contents', 'contents.parts', 'contents.parts.text',
             'contents.parts.inlineData', 'contents.parts.inlineData.mimeType',
             'contents.parts.inlineData.data', 'systemInstruction', 'systemInstruction.parts',
             'systemInstruction.parts.text', 'generationConfig'}
    for field in ('responseMimeType', 'maxOutputTokens', 'candidateCount'):
        paths.add('generationConfig.' + field)
    for schema in ('responseJsonSchema', 'responseSchema'):
        root = 'generationConfig.' + schema
        nodes = [root, root + '.properties.observations', root + '.properties.observations.items']
        nodes += [nodes[-1] + '.properties.' + name for name in (
            'text', 'bbox_px', 'category', 'quantity', 'unit', 'token_ids',
            'header_token_ids', 'conditions', 'uncertain')]
        for node in nodes:
            paths.add(node)
            for keyword in ('type', 'required', 'additionalProperties', 'minItems', 'maxItems', 'maxLength', 'enum', 'items'):
                paths.add(node + '.' + keyword)
    return paths


def field_violations(error):
    """Extract typed BadRequest paths only; descriptions/messages are ignored."""
    payload = getattr(error, 'details', None)
    payload = payload.get('error', payload) if isinstance(payload, dict) else {}
    details = payload.get('details', []) if isinstance(payload, dict) else []
    found, safe = False, []
    for detail in details[:32] if isinstance(details, list) else []:
        if not isinstance(detail, dict) or detail.get('@type') != 'type.googleapis.com/google.rpc.BadRequest':
            continue
        violations = detail.get('fieldViolations', [])
        if not isinstance(violations, list):
            continue
        found = found or bool(violations)
        for violation in violations[:32]:
            if not isinstance(violation, dict):
                continue
            path = violation.get('field')
            if not isinstance(path, str) or len(path) > 512:
                continue
            # Drop numeric array indices, retaining only a finite canonical path.
            path = re.sub(r'\[\d{1,5}\]', '', path)
            path = '.'.join(FIELD_ALIASES.get(part, part) for part in path.split('.'))
            if path not in allowed_field_paths():
                continue
            reason = violation.get('reason')
            item = {'field': path, 'category': 'FIELD_VIOLATION',
                    'reason': reason if isinstance(reason, str) and reason in VIOLATION_REASONS else None}
            if item not in safe and len(safe) < 8:
                safe.append(item)
    return ('PRESENT_ALLOWLISTED' if safe else 'PRESENT_UNRECOGNIZED' if found else 'NOT_PROVIDED'), safe


def failure_diagnostic(model, stage, *, error=None, http_status=None, response_received=None,
                       request_transmitted=None, elapsed=0, request_id=None, validation=None,
                       coordinates=None, local_validation_seconds=None):
    """Only observed HTTP responses establish transmission; unknown stays null."""
    secret = os.environ.get('GEMINI_API_KEY')
    safe_model = model if isinstance(model, str) and re.fullmatch(r'[a-z0-9.-]{1,128}', model) else None
    if secret and safe_model and secret in safe_model:
        safe_model = None
    code = getattr(error, 'code', None)
    if http_status is None and type(code) is int and 100 <= code <= 599:
        http_status = code
    if http_status is not None:
        response_received = request_transmitted = True
    name = type(error).__name__ if error is not None else None
    status = getattr(error, 'status', None)
    violation_state, violations = field_violations(error)
    result = {'provider': 'gemini', 'model': safe_model, 'operation': 'generateContent',
        'failure_stage': stage, 'http_status': http_status,
        'provider_status': status if isinstance(status, str) and status in STATUSES else None,
        'exception_category': name if name in EXCEPTIONS else 'OTHER' if name else None,
        'retry_permitted': False, 'timeout': name in {'ReadTimeout', 'ConnectTimeout',
            'WriteTimeout', 'PoolTimeout', 'TimeoutException', 'TimeoutError'} or (
                stage == 'WORKER_LIMIT' and str(error) in {'REGION_TIMEOUT', 'RUNTIME_BUDGET_EXHAUSTED'}),
        'request_transmitted': request_transmitted, 'response_received': response_received,
        'elapsed_seconds': elapsed, 'request_id': request_id, 'admission_id': None,
        'validation_category': validation if validation in VALIDATIONS else None,
        'field_violation_state': violation_state, 'field_violations': violations,
        'coordinate_failure': coordinates, 'local_validation_seconds': local_validation_seconds}
    return validate_diagnostic(result)


def validate_diagnostic(value):
    """Reject extra fields or content at worker/export boundaries."""
    keys = {'provider', 'model', 'operation', 'failure_stage', 'http_status', 'provider_status',
            'exception_category', 'retry_permitted', 'timeout', 'request_transmitted',
            'response_received', 'elapsed_seconds', 'request_id', 'admission_id', 'validation_category'}
    def reject():
        raise ValueError('Invalid safe failure diagnostics')
    # Additive: old, content-free diagnostics remain readable without invented paths.
    extra = {'field_violation_state', 'field_violations'}
    optional = extra | {'coordinate_failure', 'local_validation_seconds'}
    if (not isinstance(value, dict) or not keys <= set(value) or set(value) - keys - optional
            or bool(extra & set(value)) != (extra <= set(value))):
        reject()
    if value.get('coordinate_failure') is not None:
        validate_coordinate_failure(value['coordinate_failure'])
    seconds = value.get('local_validation_seconds')
    if seconds is not None and (type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0):
        reject()
    if extra <= set(value):
        violations = value['field_violations']
        state = value['field_violation_state']
        if not isinstance(state, str) or state not in VIOLATION_STATES or not isinstance(violations, list) or len(violations) > 8:
            reject()
        if (state == 'PRESENT_ALLOWLISTED') != bool(violations):
            reject()
        for item in violations:
            if (not isinstance(item, dict) or set(item) != {'field', 'category', 'reason'}
                    or not isinstance(item['field'], str) or item['field'] not in allowed_field_paths()
                    or item['category'] != 'FIELD_VIOLATION'
                    or item['reason'] is not None and (not isinstance(item['reason'], str) or item['reason'] not in VIOLATION_REASONS)):
                reject()
    if value['provider'] != 'gemini' or value['operation'] != 'generateContent' or value['failure_stage'] not in STAGES:
        reject()
    if value['model'] is not None and (not isinstance(value['model'], str) or not re.fullmatch(r'[a-z0-9.-]{1,128}', value['model'])):
        reject()
    if value['provider_status'] is not None and value['provider_status'] not in STATUSES:
        reject()
    if value['exception_category'] is not None and value['exception_category'] not in EXCEPTIONS:
        reject()
    if value['validation_category'] is not None and value['validation_category'] not in VALIDATIONS:
        reject()
    code = value['http_status']
    if code is not None and (type(code) is not int or not 100 <= code <= 599):
        reject()
    for key in ('request_transmitted', 'response_received'):
        if value[key] is not None and type(value[key]) is not bool:
            reject()
    if value['retry_permitted'] is not False or type(value['timeout']) is not bool:
        reject()
    if (value['response_received'] is True and value['request_transmitted'] is not True
            or code is not None and value['response_received'] is not True):
        reject()
    elapsed = value['elapsed_seconds']
    if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
        reject()
    for key, prefix in (('request_id', 'visual-request-'), ('admission_id', 'visual-admission-')):
        if value[key] is not None and (not isinstance(value[key], str) or not re.fullmatch(prefix + r'[0-9a-f]{24}', value[key])):
            reject()
    secret = os.environ.get('GEMINI_API_KEY')
    if secret and any(secret in v for v in value.values() if isinstance(v, str)):
        reject()
    if secret and any(secret in v for item in value.get('field_violations', []) for v in item.values() if isinstance(v, str)):
        reject()
    return dict(value)
