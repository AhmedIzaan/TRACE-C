"""Strict untrusted JSON and geometry validation. No semantic verification."""
import json
import math
import re

from ...ocr.rendering import RenderMetadata
from ..context_schema import identifier
from .contracts import VERSION, Status
from .coordinates import coordinate_failure, validate_coordinate_failure, finite_number

FIELDS = {
    'text': {'type': 'string', 'maxLength': 2048},
    'bbox_px': {'type': 'array', 'items': {'type': 'number'}, 'minItems': 4, 'maxItems': 4},
    'category': {'type': 'string', 'enum': ['TEXT', 'TABLE_CELL', 'NOTE', 'ANNOTATION']},
    'quantity': {'type': ['string', 'null']}, 'unit': {'type': ['string', 'null']},
    'token_ids': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 32},
    'header_token_ids': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 32},
    'conditions': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 16},
    'uncertain': {'type': 'boolean'},
}
RESPONSE_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['observations'],
    'properties': {'observations': {'type': 'array', 'maxItems': 32, 'items': {'type': 'object',
        'additionalProperties': False, 'properties': FIELDS, 'required': list(FIELDS)}}}}


class InvalidResponse(ValueError):
    def __init__(self, code, *, coordinates=None):
        self.coordinate_failure = validate_coordinate_failure(coordinates) if coordinates is not None else None
        super().__init__(code)


def _reject(code, *, coordinates=None):
    raise InvalidResponse(code, coordinates=coordinates)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _reject('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def validate_response(raw, request, limits):
    if not isinstance(raw, str) or len(raw.encode()) > limits.response_bytes:
        _reject('RESPONSE_SIZE_LIMIT')
    try:
        payload = json.loads(raw, object_pairs_hook=_object,
            parse_constant=lambda _: _reject('NONFINITE_JSON'))
    except (ValueError, TypeError, RecursionError) as error:
        if isinstance(error, InvalidResponse):
            raise
        raise InvalidResponse('INVALID_JSON') from None
    if not isinstance(payload, dict) or set(payload) != {'observations'}:
        _reject('INVALID_SCHEMA')
    observations = payload['observations']
    if not isinstance(observations, list) or len(observations) > min(32, limits.observations):
        _reject('OBSERVATION_LIMIT')
    render = RenderMetadata.from_dict(request.render)
    source = request.manifest['source']
    tokens = {t['token_id']: t for t in request.tokens}
    proposals = []
    for index, observation in enumerate(observations):
        if not isinstance(observation, dict) or set(observation) != set(FIELDS):
            _reject('INVALID_SCHEMA_OR_FABRICATED_IDENTITY', coordinates=coordinate_failure(
                index, observation.get('bbox_px') if isinstance(observation, dict) else None,
                request.render, 'INVALID_OBSERVATION_FIELDS'))
        text = observation['text']
        if not isinstance(text, str) or not text.strip() or len(text) > 2048 or '\x00' in text:
            _reject('INVALID_TEXT')
        if observation['category'] not in FIELDS['category']['enum'] or type(observation['uncertain']) is not bool:
            _reject('INVALID_SCHEMA')
        for name, cap in (('token_ids', 32), ('header_token_ids', 32), ('conditions', 16)):
            values = observation[name]
            if not isinstance(values, list) or len(values) > cap or any(not isinstance(v, str) or not v or len(v) > 2048 for v in values) or len(set(values)) != len(values):
                _reject('INVALID_REFERENCES')
        for name in ('quantity', 'unit'):
            value = observation[name]
            if value is not None and (not isinstance(value, str) or not value or value not in text):
                _reject('QUANTITY_OR_UNIT_NOT_VISIBLE_IN_PROPOSED_TEXT')
        if any(c not in text for c in observation['conditions']):
            _reject('CONDITION_NOT_VISIBLE_IN_PROPOSED_TEXT')
        box = observation['bbox_px']
        if not isinstance(box, list) or len(box) != 4 or any(not finite_number(v) for v in box):
            reason = ('MISSING_OR_NONLIST_BOX' if not isinstance(box, list) else
                      'INVALID_BOX_LENGTH' if len(box) != 4 else 'NONFINITE_OR_NONNUMERIC')
            _reject('INVALID_COORDINATES', coordinates=coordinate_failure(index, box, request.render, reason))
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 <= render.pixel_width and 0 <= y0 < y1 <= render.pixel_height):
            reason = 'REVERSED_OR_DEGENERATE' if x0 >= x1 or y0 >= y1 else 'OUTSIDE_PIXEL_LIMITS'
            _reject('OUT_OF_CROP', coordinates=coordinate_failure(index, box, request.render, reason))
        polygon = [list(render.transform.pixel_to_pdf_point(p)) for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
        if any(not (0 <= x <= render.page_width_points and 0 <= y <= render.page_height_points) for x,y in polygon):
            _reject('OUT_OF_PAGE', coordinates=coordinate_failure(
                index, box, request.render, 'OUT_OF_PAGE', page_transform_attempted=True))
        refs = observation['token_ids'] + observation['header_token_ids']
        for ref in refs:
            t = tokens.get(ref)
            if t is None or any(t.get(k) != source[k] for k in ('document_id','document_sha256','page_number','coordinate_frame')):
                _reject('FABRICATED_OR_MISMATCHED_SOURCE_REFERENCE')
        # Text citations must at least intersect the proposed local reading box.
        # Header references remain separate tentative relationships, not text support.
        pxs, pys = [p[0] for p in polygon], [p[1] for p in polygon]
        for ref in observation['token_ids']:
            points = tokens[ref]['polygon_pdf']
            if (max(p[0] for p in points) <= min(pxs) or min(p[0] for p in points) >= max(pxs)
                    or max(p[1] for p in points) <= min(pys) or min(p[1] for p in points) >= max(pys)):
                _reject('CITATION_LOCATION_MISMATCH')
        reasons = ['UNVERIFIED_VISUAL_READING']
        if observation['header_token_ids']:
            reasons.append('HEADER_ASSOCIATION_REQUIRES_INDEPENDENT_TOPOLOGY')
        if not refs:
            reasons.append('VISUAL_ANCHOR_ONLY_NO_OCR_CITATION')
        if any(re.sub(r'\s+', '', text) != re.sub(r'\s+', '', tokens[r]['text']) for r in observation['token_ids']):
            reasons.append('PROPOSED_TEXT_DIFFERS_FROM_SOURCE_OBSERVATION')
        body = {'request_id': request.request_id, 'source': source, 'crop_id': request.manifest['crop_id'],
                'provider': request.manifest['provider'], 'model': request.manifest['model'],
                'observation': observation, 'polygon_pdf': polygon}
        proposals.append({'schema_version': 1, 'artifact_type': VERSION, 'id': identifier('visual-proposal-', body),
            **body, 'status': Status.REVIEW_REQUIRED, 'reason_codes': reasons, 'schema_valid': True,
            'source_citations': [tokens[r] for r in sorted(set(refs))],
            'comparison_ready': False, 'engineering_verified': False, 'evidence_status': 'VISUAL_PROPOSAL_ONLY'})
    for left in proposals:
        for right in proposals:
            if left['id'] != right['id'] and left['observation']['bbox_px'] == right['observation']['bbox_px'] and left['observation']['text'] != right['observation']['text']:
                left['reason_codes'] = sorted(set(left['reason_codes'] + ['COMPETING_VISUAL_READINGS']))
    return proposals
