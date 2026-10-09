"""Geotechnical-first retrieval planning; previews localize, never supply evidence."""
from dataclasses import dataclass
import hashlib
import json
import re

import pymupdf as fitz

from .rendering import PageCoordinateTransform, sha256_file


TOPICS = {
    'bearing_pressure': r'\bbearing|\bsoil\s+pressure|\bgeotechnical',
    'footing_embedment': r'\bembed|\bfoundations?|\bfootings?|\bsubgrade',
    'footing_width': r'\bfootings?|\bfoundations?|\bminimum\s+width',
    'compaction': r'\bcompact|\bfill\b|\bearthwork|\bsubgrade|\bbackfill',
    'site_class': r'\bsite\s+class|\bseismic|\bdesign\s+criteria',
    'seismic_parameter': r'\bseismic|\bSDS\b|\bSD1\b|\bearthquake',
    'settlement': r'\bsettlement|\bdeflection|\bfoundations?',
    'groundwater': r'\bgroundwater|\bwater\s+table|\bdrainage|\bwaterproof',
    'concrete_strength': r'\bconcrete|\bf[\'’]c\b|\bstrength|\bschedule',
}


def localized_boxes(observations, context, patterns, *, max_regions=24):
    """Bounded note-sized search windows. Never query for a matching number."""
    boxes = []
    for text, box, confidence in observations:
        if confidence < .85 or not any(p.search(text) for p in patterns):
            continue
        x1, y1, x2, y2 = box
        if x2 <= x1 or y2 <= y1:
            continue
        height = max(6., y2-y1)
        pad_x, before, after = max(24., 2*height), max(36., 3*height), max(60., 5*height)
        proposed = [max(0., x1-pad_x), max(0., y1-before),
                    min(context.page_width_points, x2+pad_x), min(context.page_height_points, y2+after)]
        if not any(existing[0] <= proposed[0] and existing[1] <= proposed[1]
                   and existing[2] >= proposed[2] and existing[3] >= proposed[3] for existing in boxes):
            boxes.append(proposed)
    # Do not silently discard overflow hits or turn a dense sheet into dozens
    # of repeated crops. Explicitly fall back to the full-page tiled reader.
    area = sum((b[2]-b[0])*(b[3]-b[1]) for b in boxes)
    if len(boxes) > max_regions or area > .65*context.page_width_points*context.page_height_points:
        return []
    return boxes


def geotechnical_prepass(rows, native_records, primary_records):
    from .artifacts import candidates_from_tokens, token_record
    from ..evidence.extract_evidence import extract_candidate
    from ..evidence.continuations import continuation_candidates
    from .models import OCRToken
    geo_rows = {(r['document_id'], r['page']): r for r in rows if r['role'] == 'geotechnical'}
    source = [dict(t) for t in native_records if t['role'] == 'geotechnical']
    for page in primary_records:
        key = (page['context']['document_id'], page['context']['page_number'])
        if key in geo_rows:
            source.extend(token_record(OCRToken.from_dict(t), geo_rows[key],
                                       decision={'review_action': 'REVIEW'}) for t in page['tokens'])
    for t in source:
        t['semantic_page_status'] = geo_rows[(t['document_id'], t['page_number'])]['ocr_status']
        t['semantic_sheet'] = None
    token_map = {t['token_id']: t for t in source}
    candidates = []
    for key, row in geo_rows.items():
        candidates.extend(candidates_from_tokens(
            [t for t in source if (t['document_id'], t['page_number']) == key], row))
    candidates.extend(continuation_candidates(token_map))
    evidence = [e for c in candidates for e in extract_candidate(c, token_map)]
    topics = {e['kind'] for e in evidence if e['status'] == 'FOUND' and e['kind'] in TOPICS}
    # Unsupported/uncertain geology mentions may still drive retrieval. They do
    # not become accepted values. Never filter structural results by equality
    # with a geotechnical number: contradictory values must remain discoverable.
    for kind, pattern in TOPICS.items():
        if any(re.search(pattern, t['text'], re.I) for t in source):
            topics.add(kind)
    if topics & {'bearing_pressure', 'footing_embedment', 'footing_width', 'compaction'}:
        topics.add('concrete_strength')
    plan = {'schema_version': 1, 'status': 'RETRIEVAL_PLAN_NOT_ENGINEERING_VERIFICATION',
            'topics': sorted(topics), 'geotechnical_pages': len(geo_rows),
            'geotechnical_review_pages': [r['page'] for r in geo_rows.values() if r['ocr_status'] != 'SUCCEEDED'],
            'native_found_ids': sorted(e['evidence_id'] for e in evidence if e['status'] == 'FOUND'),
            'ocr_values': 'PROVISIONAL_UNTIL_SECONDARY_AND_FINAL_MODULE_9',
            'matching': 'CONCEPT_SYNONYMS_NOT_VALUES',
            'missing_evidence': 'UNRESOLVED_UNLESS_COVERAGE_IS_SUFFICIENT'}
    plan['sha256'] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    return plan, evidence


@dataclass(frozen=True)
class LocatorRaster:
    """Separate low-resolution SEARCH contract; never a Module 3 evidence render."""
    render_id: str
    document_sha256: str
    source_pdf: str
    page_number: int
    page_width_points: float
    page_height_points: float
    pixel_width: int
    pixel_height: int
    image_sha256: str
    dpi: int = 48
    is_usable: bool = True

    @property
    def transform(self):
        return PageCoordinateTransform(self.page_width_points, self.page_height_points,
                                       self.pixel_width, self.pixel_height)


def structural_search(page, context, plan, backend, directory, source_path, source_sha):
    """Scan the WHOLE page cheaply; any uncertain/no-hit scan falls back to full OCR.

    A hit prioritizes bounded 300/400-DPI regions. Unselected regions are deferred,
    never certified irrelevant or used to assert a negative comparison result.
    """
    directory.mkdir(parents=True, exist_ok=True)
    if not plan['topics']:
        return None, {'page_number': context.page_number, 'document_id': context.document_id,
                      'query_plan_sha256': plan['sha256'], 'coverage': 'FALLBACK_FULL_OCR',
                      'reason': 'NO_GEOTECHNICAL_RETRIEVAL_TOPICS'}
    patterns = [re.compile(TOPICS[k], re.I) for k in plan['topics'] if k in TOPICS]
    # Search embedded text before allocating a locator raster. These hits only
    # select subsequent high-resolution OCR areas; they are not OCR evidence.
    native = [(block[4], tuple(page.rect & (fitz.Rect(block[:4]) * page.rotation_matrix)), 1.)
              for block in page.get_text('blocks') if len(block) > 6 and block[6] == 0]
    native_boxes = localized_boxes(native, context, patterns)
    if native_boxes:
        return native_boxes, {'page_number': context.page_number, 'document_id': context.document_id,
            'source_sha256': source_sha, 'query_plan_sha256': plan['sha256'],
            'scope': 'NATIVE_TEXT_SEARCH_NOT_EVIDENCE', 'selected_boxes_pdf': native_boxes,
            'coverage': 'TARGETED_WITH_UNSELECTED_REGIONS_UNRESOLVED'}
    pix = page.get_pixmap(dpi=48, colorspace=fitz.csRGB, alpha=False)
    path = directory / f'{context.document_id}-{context.page_number}.png'
    pix.save(path)
    locator = LocatorRaster('render-locator-' + sha256_file(path)[:20], source_sha,
                            source_path, context.page_number, context.page_width_points,
                            context.page_height_points, pix.width, pix.height, sha256_file(path))
    result = backend.process_page(path, locator, context)
    record = {'page_number': context.page_number, 'document_id': context.document_id,
              'source_sha256': source_sha, 'query_plan_sha256': plan['sha256'],
              'locator_dpi': 48, 'locator_image_sha256': locator.image_sha256,
              'scope': 'WHOLE_PAGE_SEARCH_NOT_EVIDENCE', 'observations': result.to_dict(),
              'selected_boxes_pdf': [], 'coverage': 'FALLBACK_FULL_OCR'}
    if result.status.value != 'SUCCEEDED' or not result.tokens or not patterns:
        return None, record
    record['selected_boxes_pdf'] = localized_boxes(
        [(t.text, t.bbox_pdf, t.confidence) for t in result.tokens], context, patterns)
    if not record['selected_boxes_pdf']:
        return None, record
    record['coverage'] = 'TARGETED_WITH_UNSELECTED_REGIONS_UNRESOLVED'
    return record['selected_boxes_pdf'], record
