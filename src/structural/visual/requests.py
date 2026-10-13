"""Deterministic crop preparation using existing direct rendering and transforms."""
from dataclasses import asdict
import hashlib
import math
from pathlib import Path

import pymupdf as fitz

from ...ocr.checkpoints import _check_path
from ...ocr.rendering import RenderConfig, RenderMetadata, sha256_file, region_pixel_geometry
from ..context_schema import canonical, identifier
from ..resources import Factory, bounded_call
from .contracts import Mode, PROMPT_VERSION, Request, Selection, TASKS, ProviderFailure
from .providers import SYSTEM_INSTRUCTION


def authorized(selection, config, authorization):
    if config.mode == Mode.DISABLED:
        return 'DISABLED'
    if authorization is None or not authorization.permits(selection.source, config):
        return 'NOT_AUTHORIZED'
    if config.mode == Mode.LIVE:
        from .authorization import CloudAuthorization
        if not isinstance(authorization, CloudAuthorization):
            return 'LIVE_UNAVAILABLE'
        if not authorization.permits_selection(selection, config):
            return 'NOT_AUTHORIZED'
    return None


def validate_selection(selection, pdf, tokens):
    source = selection.source
    if selection.task not in TASKS or not selection.reason or not selection.region_id:
        raise ValueError('Missing bounded interpretation task or selection reason')
    if source.get('coordinate_frame') != 'ROTATED_PAGE_POINTS' or sha256_file(pdf) != source.get('document_sha256'):
        raise ValueError('Visual source identity mismatch')
    if not source.get('document_id') or type(source.get('page_number')) is not int or source['page_number'] <= 0:
        raise ValueError('Invalid visual source page')
    box = selection.bbox_pdf
    if len(box) != 4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in box):
        raise ValueError('Invalid visual crop geometry')
    with fitz.open(pdf) as doc:
        page = doc[source['page_number']-1]
        if source.get('page_rotation_degrees') != page.rotation or source.get('page_width_points') != page.rect.width or source.get('page_height_points') != page.rect.height:
            raise ValueError('Visual page geometry changed')
        if not (0 <= box[0] < box[2] <= page.rect.width and 0 <= box[1] < box[3] <= page.rect.height):
            raise ValueError('Visual crop outside source page')
    token_map = {t['token_id']: t for t in tokens}
    if len(token_map) != len(tokens) or len(set(selection.token_ids)) != len(selection.token_ids):
        raise ValueError('Duplicate source observations')
    for ref in selection.token_ids:
        t = token_map.get(ref)
        if not t or any(t.get(k) != source[k] for k in ('document_id','document_sha256','page_number','coordinate_frame')):
            raise ValueError('Visual selection has incompatible source observations')
        # Embedded text has a parser/version, not an OCR model. Preserve its
        # authoritative null model fields rather than fabricating a model identity.
        if (not t.get('engine') or not t.get('engine_version') or not t.get('polygon_pdf')
                or (t.get('source')=='OCR' and (not t.get('model_name') or not t.get('model_version')))):
            raise ValueError('Visual source observation provenance missing')
        if any(not (box[0] <= x <= box[2] and box[1] <= y <= box[3]) for x,y in t['polygon_pdf']):
            raise ValueError('Referenced observation clipped by visual selection')


def prepare_request(selection, pdf, tokens, cache, config, authorization, budget):
    denied = authorized(selection, config, authorization)
    if denied:
        raise ProviderFailure('LIVE_UNAVAILABLE' if denied == 'LIVE_UNAVAILABLE' else 'AUTHENTICATION')
    pdf = Path(pdf)
    validate_selection(selection, pdf, tokens)
    refs = tuple(sorted((t for t in tokens if t['token_id'] in selection.token_ids), key=lambda t:t['token_id']))
    # UTF-8 bytes are an intentionally conservative local text token admission proxy.
    text_bytes = len((SYSTEM_INSTRUCTION + canonical({'task': selection.task, 'observations': refs})).encode())
    if text_bytes > config.limits.input_tokens:
        raise ValueError('VISUAL_INPUT_BUDGET_EXHAUSTED')
    x, y, width, height = region_pixel_geometry(selection.bbox_pdf, 300)
    if width*height > config.limits.image_pixels:
        raise ValueError('VISUAL_PIXEL_BUDGET_EXHAUSTED')
    rendered, _ = bounded_call(Factory('render', None), 'render', (pdf, selection.source['page_number'], Path(cache)),
        {'clip_bbox_pdf': selection.bbox_pdf, 'source_label': selection.source.get('source_path', pdf.name),
         'config': RenderConfig(max_pixel_count=config.limits.image_pixels)}, budget)
    if rendered.image_path.stat().st_size > config.limits.image_bytes:
        raise ValueError('VISUAL_IMAGE_BYTE_BUDGET_EXHAUSTED')
    validate_selection(selection, pdf, tokens)
    render = rendered.metadata.to_dict()
    body = {'schema_version': 1, 'source': selection.source, 'selection': selection.manifest(),
            'crop_id': identifier('visual-crop-', render), 'crop_sha256': render['image_sha256'],
            'render': render, 'provider': config.provider, 'model': config.model,
            'config': asdict(config), 'prompt_version': PROMPT_VERSION,
            'source_observations_sha256': hashlib.sha256(canonical(refs).encode()).hexdigest(),
            'content_outside_crop': 'UNKNOWN', 'input_text_byte_bound': text_bytes}
    if config.mode == Mode.LIVE:
        body['provider_coordinate_contract'] = authorization.coordinate_contract_version
    request = Request({'request_id': identifier('visual-request-', body), **body}, str(rendered.image_path), render, refs)
    validate_request(request, pdf, config)
    if config.mode == Mode.LIVE and not authorization.permits_request(request, config):
        raise ValueError('Visual crop is outside approved transmission scope')
    return request


def validate_request(request, pdf, config):
    _check_path(Path(request.image_path))
    render = RenderMetadata.from_dict(request.render)
    manifest = dict(request.manifest)
    request_id = manifest.pop('request_id')
    if request_id != identifier('visual-request-', manifest) or canonical(manifest['render']) != canonical(render.to_dict()):
        raise ValueError('Visual request manifest changed')
    if manifest['config'] != asdict(config) or manifest['model'] != config.model or manifest['provider'] != config.provider:
        raise ValueError('Visual provider configuration changed')
    if config.mode == Mode.LIVE:
        from .coordinates import COORDINATE_VERSION
        from .normalized_coordinates import NORMALIZED_VERSION
        if manifest.get('provider_coordinate_contract', COORDINATE_VERSION) not in (COORDINATE_VERSION, NORMALIZED_VERSION):
            raise ValueError('Visual coordinate configuration changed')
    if (manifest['crop_sha256'] != render.image_sha256 or render.document_sha256 != manifest['source']['document_sha256']
            or render.page_number != manifest['source']['page_number'] or render.clip_bbox_pdf is None):
        raise ValueError('Visual crop/source binding changed')
    if sha256_file(Path(pdf)) != render.document_sha256 or sha256_file(Path(request.image_path)) != render.image_sha256:
        raise ValueError('Visual source/image hash mismatch')
    if Path(request.image_path).stat().st_size > config.limits.image_bytes or render.pixel_width*render.pixel_height > config.limits.image_pixels:
        raise ValueError('Visual image budget exhausted')
    if hashlib.sha256(canonical(request.tokens).encode()).hexdigest() != manifest['source_observations_sha256']:
        raise ValueError('Visual source observations changed')
    selected = dict(manifest['selection'])
    selection_id = selected.pop('selection_id')
    selection = Selection(**selected)
    if selection.manifest()['selection_id'] != selection_id or selection.source != manifest['source']:
        raise ValueError('Visual selection identity changed')
    validate_selection(selection,Path(pdf),request.tokens)
    if tuple(selection.bbox_pdf) != render.clip_bbox_pdf or render.page_rotation_degrees != selection.source['page_rotation_degrees']:
        raise ValueError('Visual crop geometry changed')
    image = fitz.Pixmap(request.image_path)
    if (image.width, image.height) != (render.pixel_width, render.pixel_height):
        raise ValueError('Visual image geometry mismatch')
