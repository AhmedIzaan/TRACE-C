"""Display-only, bounded original-page overviews; never OCR render metadata."""
from pathlib import Path
import hashlib, math, threading
from collections import OrderedDict
from src.demo.contracts import DemoError
from src.demo_pipeline.admission import validate_side
from src.ocr.rendering import sha256_file
from src.structural.resources import bounded_call
from src.structural.router import RoutingPolicy, RunBudget


def render_overview(pdf, page_number, expected_hash):
    import pymupdf as fitz
    if sha256_file(Path(pdf)) != expected_hash:
        raise DemoError('SOURCE_CHANGED')
    with fitz.open(pdf) as doc:
        page = doc[page_number - 1]
        width, height = page.rect.width, page.rect.height
        if not all(math.isfinite(x) and 0 < x <= 100_000 for x in (width, height)):
            raise DemoError('PREVIEW_GEOMETRY_LIMIT')
        scale = min(1600 / width, 1600 / height, 1.5)
        if math.ceil(width * scale) * math.ceil(height * scale) > 2_000_000:
            raise DemoError('PREVIEW_PIXEL_LIMIT')
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False, colorspace=fitz.csRGB)
        image = pix.tobytes('png')
        if len(image) > 8_000_000:
            raise DemoError('PREVIEW_BYTE_LIMIT')
        result = {'schema': 'TRACE_C_SOURCE_OVERVIEW_V1', 'coordinate_frame': 'ROTATED_PAGE_POINTS',
            'page_number': page_number, 'rotation': page.rotation, 'page_width_points': width,
            'page_height_points': height, 'pixel_width': pix.width, 'pixel_height': pix.height,
            'scale_x': scale, 'scale_y': scale, 'pixel_origin': [pix.x, pix.y],
            'image_sha256': hashlib.sha256(image).hexdigest(), 'document_sha256': expected_hash,
            'validation_status': 'SOURCE_HASH_GEOMETRY_VALIDATED', 'display_only': True}
    if sha256_file(Path(pdf)) != expected_hash:
        raise DemoError('SOURCE_CHANGED')
    return result, image


class OverviewFactory:
    def __call__(self): return self
    def render(self, *args): return render_overview(*args)


class SourcePages:
    def __init__(self):
        self.cache = OrderedDict()
        self.lock = threading.Lock()

    def get(self, registry, sample_id):
        path, manifest, sample = registry.sample(sample_id)
        role = next(iter(sample['sides']))
        pdf, _, _ = validate_side(path, manifest, sample, role, registry.workspace)
        side = sample['sides'][role]
        key = (side['source']['document_sha256'], side['page_number'])
        if not self.lock.acquire(blocking=False):
            raise DemoError('PREVIEW_BUSY')
        try:
            if key not in self.cache:
                budget = RunBudget(RoutingPolicy(max_seconds=12, region_seconds=10, max_memory_mb=512))
                result, _ = bounded_call(OverviewFactory(), 'render', (str(pdf), side['page_number'], key[0]), {}, budget)
                self.cache[key] = result
                while len(self.cache) > 6: self.cache.popitem(last=False)
            meta, image = self.cache[key]
            self.cache.move_to_end(key)
            return {**meta, 'sample_id': sample_id, 'document_name': side['source']['document_name'],
                'role': role, 'crop_bbox_pdf': side['context']['crop_bbox_pdf']}, image
        finally:
            self.lock.release()
