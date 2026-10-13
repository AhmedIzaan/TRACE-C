"""Explicit PNG pixel contract and bounded content-free rejection metadata."""
import math

COORDINATE_VERSION = 'png-pixel-xyxy-1'
REJECTIONS = {'INVALID_OBSERVATION_FIELDS', 'MISSING_OR_NONLIST_BOX', 'INVALID_BOX_LENGTH',
              'NONFINITE_OR_NONNUMERIC', 'REVERSED_OR_DEGENERATE', 'OUTSIDE_PIXEL_LIMITS', 'OUT_OF_PAGE'}
MARKERS = {'NON_NUMERIC', 'NONFINITE', 'NUMERIC_LIMIT'}


def finite_number(value):
    # Python integers are finite even when converting one to float would overflow.
    return type(value) is int or type(value) is float and math.isfinite(value)


def coordinate_contract(render):
    width, height = render['pixel_width'], render['pixel_height']
    if any(type(v) is not int or v <= 0 for v in (width, height)):
        raise ValueError('Invalid coordinate raster dimensions')
    return {'version': COORDINATE_VERSION, 'frame': 'SUPPLIED_PNG_CROP', 'units': 'ABSOLUTE_PIXELS',
            'bbox_field': 'bbox_px', 'order': ['x0', 'y0', 'x1', 'y1'], 'origin': 'TOP_LEFT',
            'x_direction': 'RIGHT', 'y_direction': 'DOWN', 'width_px': width, 'height_px': height,
            'x_rule': f'0 <= x0 < x1 <= {width}', 'y_rule': f'0 <= y0 < y1 <= {height}',
            'normalization': 'NONE', 'pdf_page_coordinates': False}


def coordinate_failure(index, box, render, rejection, *, page_transform_attempted=False):
    """Only bounded numeric values/known markers, never text or raw response."""
    values = []
    for value in box[:8] if isinstance(box, list) else []:
        if type(value) not in (int, float):
            values.append('NON_NUMERIC')
        elif not finite_number(value):
            values.append('NONFINITE')
        elif abs(value) > 1e12:
            values.append('NUMERIC_LIMIT')
        else:
            values.append(value)
    result = {'contract_version': COORDINATE_VERSION, 'observation_index': index,
              'reported_bbox_px': values, 'reported_box_length': len(box) if isinstance(box, list) else None,
              'values_complete': isinstance(box, list) and len(box) <= 8 and all(type(v) in (int, float) for v in values),
              'width_px': render['pixel_width'], 'height_px': render['pixel_height'],
              'expected_order': 'XYXY', 'expected_units': 'ABSOLUTE_PNG_PIXELS',
              'rejection': rejection, 'normalization_attempted': False,
              'page_transform_attempted': page_transform_attempted}
    return validate_coordinate_failure(result)


def validate_coordinate_failure(value):
    keys = {'contract_version', 'observation_index', 'reported_bbox_px', 'reported_box_length',
            'values_complete', 'width_px', 'height_px', 'expected_order', 'expected_units',
            'rejection', 'normalization_attempted', 'page_transform_attempted'}
    def reject():
        raise ValueError('Invalid safe coordinate diagnostics')
    if not isinstance(value, dict) or set(value) != keys:
        reject()
    if (value['contract_version'] != COORDINATE_VERSION or value['expected_order'] != 'XYXY'
            or value['expected_units'] != 'ABSOLUTE_PNG_PIXELS' or value['normalization_attempted'] is not False):
        reject()
    if type(value['observation_index']) is not int or not 0 <= value['observation_index'] < 32:
        reject()
    if any(type(value[k]) is not int or not 0 < value[k] <= 100_000_000 for k in ('width_px', 'height_px')):
        reject()
    if type(value['values_complete']) is not bool or type(value['page_transform_attempted']) is not bool:
        reject()
    if not isinstance(value['rejection'], str) or value['rejection'] not in REJECTIONS:
        reject()
    length, box = value['reported_box_length'], value['reported_bbox_px']
    if (length is not None and (type(length) is not int or length < 0)
            or not isinstance(box, list) or len(box) > 8 or (length is None and box)
            or length is not None and len(box) != min(length, 8)):
        reject()
    for item in box:
        if type(item) in (int, float):
            if not finite_number(item) or abs(item) > 1e12:
                reject()
        elif not isinstance(item, str) or item not in MARKERS:
            reject()
    complete = length is not None and length <= 8 and all(type(v) in (int, float) for v in box)
    if value['values_complete'] != complete:
        reject()
    return dict(value)
