"""Observable pre-OCR page geometry; image/vector presence never proves text."""
from dataclasses import asdict
import re

import pymupdf as fitz

from src.extraction.baseline_candidate_extractor import normalize_text
from src.ocr.selection import NativeTextSignals, decide_ocr
from .diagnostics import identity


def polygon(box):
    a, b, c, d = box
    return [[a, b], [c, b], [c, d], [a, d]]


def bounds(box, page):
    rect = fitz.Rect(box) & page.rect
    return list(rect) if not rect.is_empty and not rect.is_infinite else None


def merge_boxes(boxes, padding, page):
    groups = []
    for box in sorted(boxes):
        current = fitz.Rect(box)
        current = fitz.Rect(current.x0-padding, current.y0-padding,
                            current.x1+padding, current.y1+padding) & page.rect
        changed = True
        while changed:
            changed = False
            for other in list(groups):
                if current.intersects(other) or current == other:
                    current |= other
                    groups.remove(other)
                    changed = True
        groups.append(current)
    return sorted(list(box) for box in groups)


def sampled_fraction(boxes, width, height):
    return sum(any(a <= (x+.5)*width/32 < c and b <= (y+.5)*height/32 < d
                   for a,b,c,d in boxes) for y in range(32) for x in range(32))/1024


def profile_page(page, source, policy, selection):
    """Return bounded signal regions in ROTATED_PAGE_POINTS, without OCR."""
    text = normalize_text(page.get_text('text', sort=True))
    signals = NativeTextSignals.from_page(page, text)
    native_decision = decide_ocr(NativeTextSignals.from_text(text), selection)
    blocks = page.get_text('dict', flags=fitz.TEXTFLAGS_TEXT)['blocks']
    lines = []
    for block in blocks:
        if block['type'] != 0:
            continue
        for line in block['lines']:
            value = ' '.join(span['text'] for span in line['spans'])
            box = bounds(fitz.Rect(line['bbox']) * page.rotation_matrix, page)
            if box and value.strip():
                lines.append((box, value))
    # get_drawings is geometry, not a text detector; cap inspection explicitly.
    drawings = page.get_drawings()
    truncated = len(drawings) > policy.max_profile_items or any(len(d['items'])>policy.max_profile_items for d in drawings)
    drawings = drawings[:policy.max_profile_items]
    native_truncated = len(lines) > policy.max_profile_items
    lines = lines[:policy.max_profile_items]
    images = page.get_image_info()
    image_truncated = len(images) > policy.max_profile_items
    image_boxes = [box for info in images[:policy.max_profile_items]
                   if (box := bounds(fitz.Rect(info['bbox']) * page.rotation_matrix, page))]
    source = {**source, 'page_number': page.number+1, 'coordinate_frame': 'ROTATED_PAGE_POINTS'}
    regions = []
    def add(box, kind, origin, reasons, **observations):
        entry = {'source': source, 'polygon_pdf': polygon(box), 'bbox_pdf': box,
            'region_type': kind, 'origin': origin, 'reason_codes': reasons,
            'signals': observations}
        entry['region_id'] = identity('region-profile-', entry)
        regions.append(entry)
    for box in merge_boxes([b for b,_ in lines], 0, page):
        values = ' '.join(t for b,t in lines if fitz.Rect(box).contains(fitz.Rect(b)))
        kind = ('TABLE_OR_SCHEDULE' if re.search(r'\b(schedule|table|matrix|legend)\b', values, re.I)
                else 'GENERAL_NOTES' if re.search(r'\bnotes?\b', values, re.I) else 'NATIVE_TEXT')
        add(box, kind, 'NATIVE_LAYOUT', ['EMBEDDED_TEXT_OBSERVED'],
            native_reliable=native_decision.native_text_reliable,
            native_chars=len(values), clipped_at_page_edge=any(v in (0, page.rect.width, page.rect.height) for v in box))
    # Do not classify image pixels as text. A raster gap gets an inspection probe.
    gaps = merge_boxes(list(signals.uncovered_image_boxes), policy.context_padding_points, page)
    # Include complete embedded lines crossing the padded image boundary.
    # This is geometric context, never a semantic association.
    expanded=[]
    for box in gaps:
        current=fitz.Rect(box)
        changed=True
        while changed:
            previous=list(current)
            for line_box,_ in lines:
                if current.intersects(fitz.Rect(line_box)):
                    current|=fitz.Rect(line_box)
            changed=list(current)!=previous
        expanded.append(list(current))
    gaps=merge_boxes(expanded,0,page)
    for box in gaps:
        add(box, 'UNKNOWN', 'RASTER_GAP', ['RASTER_CONTENT_NOT_REPRESENTED_BY_NATIVE_TEXT'],
            possible_raster_text=True, text_presence_verified=False)
    horizontal, vertical = [], []
    for drawing in drawings:
        for item in drawing['items'][:policy.max_profile_items]:
            if item[0] == 'l':
                a, b = item[1] * page.rotation_matrix, item[2] * page.rotation_matrix
                if abs(a.y-b.y) < .5 and abs(a.x-b.x) > 8:
                    horizontal.append([min(a.x,b.x),a.y,max(a.x,b.x),a.y])
                elif abs(a.x-b.x) < .5 and abs(a.y-b.y) > 8:
                    vertical.append([a.x,min(a.y,b.y),a.x,max(a.y,b.y)])
    # A crossing grid is table-like geometry, still not verified table semantics.
    crossings = sum(h[0] <= v[0] <= h[2] and v[1] <= h[1] <= v[3]
                    for h in horizontal[:128] for v in vertical[:128])
    if len(horizontal) >= 3 and len(vertical) >= 3 and crossings >= 9:
        grid = bounds([min(v[0] for v in vertical),min(h[1] for h in horizontal),
                       max(v[0] for v in vertical),max(h[1] for h in horizontal)],page)
        if grid:
            add(grid,'TABLE_OR_SCHEDULE','VECTOR_GRID',['CROSSING_GRID_GEOMETRY'],
                table_semantics_verified=False, crossings=crossings)
    if drawings:
        add(list(page.rect),'UNKNOWN','VECTOR_GEOMETRY',['VECTOR_OR_OUTLINED_CONTENT_UNRESOLVED'],
            drawing_paths_observed=len(drawings), text_presence_verified=False)
    if truncated or native_truncated or image_truncated:
        add(list(page.rect),'UNKNOWN','PROFILE_LIMIT',['PROFILE_ITEM_LIMIT'],
            limit=policy.max_profile_items)
    if not regions:
        add(list(page.rect),'UNKNOWN','PAGE_FALLBACK',['NO_LOCALIZABLE_CONTENT'], blank_candidate=not text and not images and not drawings)
    if len(regions)>policy.max_regions:
        regions=sorted(regions,key=lambda r:(r['origin']!='RASTER_GAP',r['region_id']))[:max(0,policy.max_regions-1)]
        add(list(page.rect),'UNKNOWN','PROFILE_LIMIT',['PROFILE_REGION_LIMIT'],limit=policy.max_regions)
    return {'schema_version':1,'artifact_type':'TRACE_C_STRUCTURAL_PROFILE_V1','source':source,
        'page_width_points':page.rect.width,'page_height_points':page.rect.height,
        'page_rotation_degrees':page.rotation,'native_signals':asdict(signals),
        'native_text_reliable':native_decision.native_text_reliable,
        'native_coverage_fraction':sampled_fraction([b for b,_ in lines],page.rect.width,page.rect.height),
        'raster_coverage_fraction':sampled_fraction(image_boxes,page.rect.width,page.rect.height),
        'regions':sorted(regions,key=lambda r:r['region_id']),
        'engineering_completeness_verified':False,
        'limitations':['Geometry does not establish text presence or engineering completeness',
                       'Outlined lettering cannot be reliably localized from vector paths',
                       'Coverage fractions are sampled geometry, not semantic coverage']}
