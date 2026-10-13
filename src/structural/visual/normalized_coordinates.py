"""Version-selected Gemini YXYX conversion; canonical validation stays authoritative."""
import json

from ..context_schema import canonical
from .coordinates import coordinate_failure, finite_number
from .validation import FIELDS, InvalidResponse, _object

NORMALIZED_VERSION = 'gemini-normalized-yxyx-1000-v1'


def normalized_contract(render):
    width, height = render['pixel_width'], render['pixel_height']
    if any(type(v) is not int or not 0 < v <= 100_000_000 for v in (width, height)):
        raise ValueError('Invalid coordinate raster dimensions')
    return {'version': NORMALIZED_VERSION, 'frame': 'SUPPLIED_PNG_CROP',
            'bbox_field': 'bbox_yxyx_1000', 'order': ['ymin', 'xmin', 'ymax', 'xmax'],
            'origin': 'TOP_LEFT', 'x_direction': 'RIGHT', 'y_direction': 'DOWN',
            'width_px': width, 'height_px': height, 'units': 'NORMALIZED_0_1000',
            'y_rule': '0 <= ymin < ymax <= 1000', 'x_rule': '0 <= xmin < xmax <= 1000',
            'pdf_page_coordinates': False}


def normalized_to_pixels(box, width, height):
    normalized_contract({'pixel_width': width, 'pixel_height': height})
    if not isinstance(box, list) or len(box) != 4 or any(not finite_number(v) for v in box):
        raise InvalidResponse('INVALID_COORDINATES')
    ymin, xmin, ymax, xmax = box
    if not (0 <= ymin < ymax <= 1000 and 0 <= xmin < xmax <= 1000):
        raise InvalidResponse('OUT_OF_CROP')
    return [xmin / 1000 * width, ymin / 1000 * height,
            xmax / 1000 * width, ymax / 1000 * height]


def coordinate_record(index, box, render, converted=None):
    # Reuse numeric-only sanitization; do not label normalized values as pixels.
    safe = coordinate_failure(index, box, render, 'NONFINITE_OR_NONNUMERIC')
    return {'contract_version': NORMALIZED_VERSION, 'observation_index': index,
            'reported_bbox_yxyx_1000': safe['reported_bbox_px'],
            'reported_box_length': safe['reported_box_length'], 'values_complete': safe['values_complete'],
            'width_px': safe['width_px'], 'height_px': safe['height_px'],
            'converted_bbox_px': converted, 'conversion_attempted': converted is not None,
            'validation_status': 'PENDING' if converted is not None else 'REJECTED',
            'rejection': None if converted is not None else 'INVALID_NORMALIZED_BOX'}


def validate_records(records):
    if not isinstance(records, list) or len(records) > 32:
        raise ValueError('Invalid normalized coordinate diagnostics')
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError('Invalid normalized coordinate diagnostics')
        required = set(coordinate_record(0, [], {'pixel_width': 1, 'pixel_height': 1}))
        if (set(record) != required or record['contract_version'] != NORMALIZED_VERSION
                or type(record['observation_index']) is not int or record['observation_index'] != index):
            raise ValueError('Invalid normalized coordinate diagnostics')
        box = record['reported_bbox_yxyx_1000']
        from .coordinates import validate_coordinate_failure, COORDINATE_VERSION
        validate_coordinate_failure({'contract_version': COORDINATE_VERSION, 'observation_index': index,
            'reported_bbox_px': box, 'reported_box_length': record['reported_box_length'],
            'values_complete': record['values_complete'], 'width_px': record['width_px'],
            'height_px': record['height_px'], 'expected_order': 'XYXY', 'expected_units': 'ABSOLUTE_PNG_PIXELS',
            'rejection': 'NONFINITE_OR_NONNUMERIC', 'normalization_attempted': False, 'page_transform_attempted': False})
        converted = record['converted_bbox_px']
        if converted is not None:
            expected = normalized_to_pixels(box, record['width_px'], record['height_px'])
            if (not isinstance(converted, list) or len(converted) != 4
                    or converted != expected or any(not finite_number(v) for v in converted)
                    or record['conversion_attempted'] is not True):
                raise ValueError('Invalid normalized coordinate diagnostics')
        elif record['conversion_attempted'] is not False:
            raise ValueError('Invalid normalized coordinate diagnostics')
        if (record['validation_status'] not in ('PENDING', 'PASSED', 'REJECTED')
                or record['rejection'] not in (None, 'INVALID_NORMALIZED_BOX', 'CANONICAL_VALIDATION_FAILED', 'RESPONSE_REJECTED')
                or record['validation_status'] == 'PASSED' and (converted is None or record['rejection'] is not None)
                or record['validation_status'] == 'REJECTED' and record['rejection'] is None):
            raise ValueError('Invalid normalized coordinate diagnostics')
    return records


def adapt_normalized(raw, request, limits):
    records = []
    try:
        if not isinstance(raw, str) or len(raw.encode()) > limits.response_bytes:
            raise InvalidResponse('RESPONSE_SIZE_LIMIT')
        def nonfinite(_):
            raise InvalidResponse('NONFINITE_JSON')
        try:
            payload = json.loads(raw, object_pairs_hook=_object, parse_constant=nonfinite)
        except InvalidResponse:
            raise
        except (ValueError, TypeError, RecursionError):
            raise InvalidResponse('INVALID_JSON') from None
        if (not isinstance(payload, dict) or set(payload) != {'coordinate_contract', 'observations'}
                or payload['coordinate_contract'] != NORMALIZED_VERSION):
            raise InvalidResponse('INVALID_SCHEMA_OR_FABRICATED_IDENTITY')
        observations = payload['observations']
        if not isinstance(observations, list) or len(observations) > min(32, limits.observations):
            raise InvalidResponse('INVALID_SCHEMA')
        converted = []
        fields = (set(FIELDS) - {'bbox_px'}) | {'bbox_yxyx_1000'}
        for index, observation in enumerate(observations):
            if not isinstance(observation, dict) or set(observation) != fields:
                raise InvalidResponse('INVALID_SCHEMA_OR_FABRICATED_IDENTITY')
            box = observation['bbox_yxyx_1000']
            record = coordinate_record(index, box, request.render)
            records.append(record)
            pixels = normalized_to_pixels(box, request.render['pixel_width'], request.render['pixel_height'])
            record.update(converted_bbox_px=pixels, conversion_attempted=True, validation_status='PENDING', rejection=None)
            local = {k: v for k, v in observation.items() if k != 'bbox_yxyx_1000'}
            local['bbox_px'] = pixels
            converted.append(local)
        return canonical({'observations': converted}), records
    except InvalidResponse as error:
        for record in records:
            record.update(validation_status='REJECTED', rejection=record['rejection'] or 'RESPONSE_REJECTED')
        error.provider_coordinates = validate_records(records)
        raise
