"""Re-read overlapping line fragments from original pixels; never guess digits."""
from dataclasses import replace
import hashlib
import math

import pymupdf as fitz

from .tiling import normalize_ocr_text
from .checkpoints import CheckpointError


def reread_seams(tokens, *, image_path, render, context, backend, cache_dir,
                 max_pixels=4_000_000, max_width=4000):
    values = tuple(tokens)
    parents = list(range(len(values)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for i, left in enumerate(values):
        for j in range(i + 1, len(values)):
            right = values[j]
            if not left.tile_id or not right.tile_id or left.tile_id == right.tile_id:
                continue
            a, b = left.bbox_pdf, right.bbox_pdf
            height = min(a[3] - a[1], b[3] - b[1])
            vertical = min(a[3], b[3]) - max(a[1], b[1])
            horizontal = min(a[2], b[2]) - max(a[0], b[0])
            # Only physically overlapping detections on the SAME line. Adjacent
            # columns/table cells and merely nearby paragraphs are not stitched.
            if height <= 0 or vertical < .65 * height or horizontal <= 0:
                continue
            if normalize_ocr_text(left.text) == normalize_ocr_text(right.text):
                continue  # Exact duplicates are handled by ordinary deduplication.
            li, rj = find(i), find(j)
            parents[max(li, rj)] = min(li, rj)
    groups = {}
    for i, token in enumerate(values):
        groups.setdefault(find(i), []).append(token)
    result = []
    page_pixels = None
    cache_dir.mkdir(parents=True, exist_ok=True)
    for group in groups.values():
        if len(group) == 1:
            result.extend(group)
            continue
        identifiers = tuple(sorted(t.token_id for t in group))
        box = (max(0, min(t.bbox_pdf[0] for t in group) - 3),
               max(0, min(t.bbox_pdf[1] for t in group) - 3),
               min(context.page_width_points, max(t.bbox_pdf[2] for t in group) + 3),
               min(context.page_height_points, max(t.bbox_pdf[3] for t in group) + 3))
        a = render.transform.pdf_to_pixel_point(box[:2])
        b = render.transform.pdf_to_pixel_point(box[2:])
        clip = fitz.IRect(math.floor(a[0]), math.floor(a[1]), math.ceil(b[0]), math.ceil(b[1]))
        repaired = ()
        try:
            if clip.width * clip.height > max_pixels or clip.width > max_width:
                raise ValueError('SEAM_REREAD_BUDGET_EXCEEDED')
            if page_pixels is None:
                page_pixels = fitz.Pixmap(str(image_path))
            crop = fitz.Pixmap(page_pixels, page_pixels.width, page_pixels.height, clip)
            identity = hashlib.sha256('|'.join(identifiers).encode()).hexdigest()[:20]
            crop_path = cache_dir / (identity + '.png')
            crop.save(crop_path)
            from .rendering import sha256_file
            reread = backend.process_tile(crop_path, render, context,
                                          tile_id='tile-seam-' + identity,
                                          tile_sha256=sha256_file(crop_path),
                                          x=clip.x0, y=clip.y0, width=clip.width,
                                          height=clip.height, is_blank=False)
            # Multiple overlapping fragments after re-reading are not resolved.
            if reread.status.value != 'SUCCEEDED' or not reread.tokens or len(reread.tokens) != 1:
                raise ValueError('SEAM_REREAD_NOT_SINGLE_COMPLETE_LINE')
            line = reread.tokens[0]
            original_left = min(t.bbox_pdf[0] for t in group)
            original_right = max(t.bbox_pdf[2] for t in group)
            if line.bbox_pdf[0] > original_left + 3 or line.bbox_pdf[2] < original_right - 3:
                raise ValueError('SEAM_REREAD_INCOMPLETE_GEOMETRY')
            repaired = tuple(replace(t, stitching_source_token_ids=identifiers) for t in reread.tokens)
        except CheckpointError:
            raise
        except Exception:
            result.extend(replace(t, reading_warnings=tuple(sorted(set(
                t.reading_warnings + ('UNRESOLVED_TILE_SEAM',)))),
                stitching_source_token_ids=identifiers) for t in group)
        else:
            result.extend(repaired)
    return tuple(result)
