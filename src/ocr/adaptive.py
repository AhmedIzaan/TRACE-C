"""Bounded source-pixel recognition retries, never text-conditioned corrections.

Variants of one recognizer are not independent votes. A retry can replace a
low-confidence reading only when both variants reproduce that same reading.
Cross-engine confirmation remains the responsibility of disagreement.py.
"""
from dataclasses import dataclass, replace
import math
import time

from .disagreement import is_critical_reading, normalize_reading


@dataclass(frozen=True)
class AdaptiveConfig:
    enabled: bool = True
    max_words: int = 48
    max_crop_pixels: int = 16_000_000
    max_word_pixels: int = 200_000
    max_seconds: float = 20.0

    def __post_init__(self):
        for name in ('max_words', 'max_crop_pixels', 'max_word_pixels'):
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise ValueError(f'{name} must be a positive integer')
        if not math.isfinite(self.max_seconds) or self.max_seconds <= 0:
            raise ValueError('max_seconds must be positive and finite')


def retry_words(request, tokens, recognizer, config):
    """Keep failures/conflicts unchanged; return auditable successful replacements.

    The time budget is checked between calls, not a process-level timeout. The
    enclosing benchmark/worker must enforce a hard inference deadline.
    """
    if not config.enabled:
        return tuple(tokens), (), ()
    selected = [t for t in tokens if t.confidence < (.95 if is_critical_reading(t.text) else .90)]
    selected.sort(key=lambda t: (not is_critical_reading(t.text), t.confidence, t.token_id))
    if not selected:
        return tuple(tokens), (), ()
    if request.crop.width * request.crop.height > config.max_crop_pixels:
        return tuple(tokens), (), ('ADAPTIVE_CROP_PIXEL_LIMIT',)
    import numpy as np
    from PIL import Image, ImageOps
    request.validate()
    started = time.monotonic()
    # Invert the actual render mapping, including rotation/offset. This also
    # works with benchmark transforms without assuming dpi-only coordinates.
    origin, px, py = request.render.transform.pixel_to_pdf_polygon(((0, 0), (1, 0), (0, 1)))
    inverse = np.linalg.inv(np.array([[px[0]-origin[0], py[0]-origin[0]],
                                     [px[1]-origin[1], py[1]-origin[1]]]))
    replacements, attempts, warnings = {}, [], []
    if len(selected) > config.max_words:
        warnings.append('ADAPTIVE_WORD_LIMIT')
    with Image.open(request.crop.image_path) as source:
        source = source.convert('RGB')
        for token in selected[:config.max_words]:
            if time.monotonic() - started >= config.max_seconds:
                warnings.append('ADAPTIVE_TIME_LIMIT')
                break
            points = [inverse @ (np.array(p) - origin) - (request.crop.x, request.crop.y)
                      for p in token.polygon_pdf]
            x1 = max(0, math.floor(min(p[0] for p in points)))
            y1 = max(0, math.floor(min(p[1] for p in points)))
            x2 = min(source.width, math.ceil(max(p[0] for p in points)))
            y2 = min(source.height, math.ceil(max(p[1] for p in points)))
            record = {'token_id': token.token_id, 'original_text': token.text,
                      'original_confidence': token.confidence, 'crop_box': [x1,y1,x2,y2],
                      'source_image_sha256': request.crop.image_sha256, 'readings': [],
                      'status': 'UNRESOLVED'}
            attempts.append(record)
            # Padding and two RGB copies count toward the allocation limit.
            if x2 <= x1 or y2 <= y1 or (x2-x1+8)*(y2-y1+8)*2 > config.max_word_pixels:
                record['status'] = 'PIXEL_LIMIT'
                continue
            word = source.crop((x1,y1,x2,y2))
            variants = [('padded_source', ImageOps.expand(word, border=4, fill='white')),
                        ('padded_autocontrast', ImageOps.expand(ImageOps.autocontrast(word), border=4, fill='white'))]
            try:
                output = recognizer([np.array(im, copy=True) for _, im in variants])
                if len(output) != len(variants):
                    raise ValueError('Recognition retry count mismatch')
                for (name, _), (text, confidence) in zip(variants, output):
                    score = float(confidence)
                    if not isinstance(text, str) or not text.strip() or not math.isfinite(score) or not 0 <= score <= 1:
                        raise ValueError('Invalid recognition retry reading')
                    record['readings'].append({'variant': name, 'text': text, 'confidence': score})
                if all(normalize_reading(r['text']) == normalize_reading(token.text) for r in record['readings']):
                    confidence = min(r['confidence'] for r in record['readings'])
                    if confidence > token.confidence:
                        # Keep raw original confidence in attempts; never relabel
                        # a conflict or use the maximum of disagreeing variants.
                        replacements[token.token_id] = replace(token, confidence=confidence)
                        record['status'] = 'STABLE_REREADING'
                else:
                    record['status'] = 'CONFLICT'
            except Exception as error:
                record['status'] = 'FAILED'
                record['error'] = f'{type(error).__name__}: {error}'
                warnings.append('ADAPTIVE_RECOGNITION_FAILED')
                break  # Do not repeatedly invoke a broken runtime.
    return tuple(replacements.get(t.token_id, t) for t in tokens), tuple(attempts), tuple(warnings)
