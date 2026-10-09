"""Deterministic, budgeted recognition variants; coordinates stay on source pixels."""
import math


def word_variants(word, points, pixel_budget):
    import numpy as np
    from PIL import Image, ImageOps
    width, height = word.size
    edge = points[1] - points[0]
    angle = math.degrees(math.atan2(float(edge[1]), float(edge[0])))
    gray = np.asarray(word.convert('L'))
    low, high = (float(v) for v in np.percentile(gray, (5, 95)))
    # Normalize polygon direction; do not guess an upside-down reading.
    while angle > 90:
        angle -= 180
    while angle < -90:
        angle += 180
    scale = min(3., max(1., 40./max(1, min(width, height))))
    diagnostics = {'angle_degrees': angle, 'contrast_5_95': high-low,
                   'source_size': [width,height], 'requested_scale': scale,
                   'operations': [], 'budget_limited': False}
    baseline = ImageOps.expand(word, border=4, fill='white')
    remaining = pixel_budget - baseline.width*baseline.height
    # Bound the expanded rotation canvas before rotation/resize allocations.
    radians = math.radians(angle)
    rotated_width = abs(width*math.cos(radians)) + abs(height*math.sin(radians)) + 2
    rotated_height = abs(width*math.sin(radians)) + abs(height*math.cos(radians)) + 2
    bound = (math.ceil(rotated_width*scale)+8)*(math.ceil(rotated_height*scale)+8)
    if bound > remaining:
        scale = 1.
        angle = 0.
        diagnostics['budget_limited'] = True
    prepared = word
    if 1. <= abs(angle) <= 90. and not diagnostics['budget_limited']:
        prepared = prepared.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor='white')
        diagnostics['operations'].append('ROTATE_FROM_SOURCE_POLYGON')
    if scale > 1.:
        prepared = prepared.resize((math.ceil(prepared.width*scale), math.ceil(prepared.height*scale)), Image.Resampling.LANCZOS)
        diagnostics['operations'].append('UPSCALE_SMALL_TEXT')
    if high-low < 160:
        prepared = ImageOps.autocontrast(prepared, cutoff=1)
        diagnostics['operations'].append('AUTOCONTRAST_LOW_CONTRAST')
    prepared = ImageOps.expand(prepared, border=4, fill='white')
    if baseline.width*baseline.height + prepared.width*prepared.height > pixel_budget:
        raise ValueError('Prepared word exceeds pixel budget')
    return [('padded_source', baseline), ('quality_adapted', prepared)], diagnostics
