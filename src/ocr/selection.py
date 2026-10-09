"""Auditable policy for deciding when native PDF text requires OCR fallback."""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class NativeTextSignals:
    native_text_chars: int
    alphanumeric_chars: int
    replacement_chars: int = 0
    extraction_error: bool = False
    uncovered_image_fraction: float = 0.0
    # None preserves conservative behavior for callers with aggregate-only data.
    largest_uncovered_image_fraction: float | None = None
    uncovered_image_boxes: tuple[tuple[float, float, float, float], ...] = ()

    def __post_init__(self) -> None:
        if min(self.native_text_chars, self.alphanumeric_chars, self.replacement_chars) < 0:
            raise ValueError("Native-text signal counts cannot be negative")
        if self.alphanumeric_chars > self.native_text_chars:
            raise ValueError("alphanumeric_chars cannot exceed native_text_chars")
        if self.replacement_chars > self.native_text_chars:
            raise ValueError("replacement_chars cannot exceed native_text_chars")
        if not 0 <= self.uncovered_image_fraction <= 1:
            raise ValueError("uncovered_image_fraction must be between 0 and 1")
        if self.largest_uncovered_image_fraction is not None and not (
            0 <= self.largest_uncovered_image_fraction <= self.uncovered_image_fraction
        ):
            raise ValueError("Largest image fraction must be between zero and total uncovered area")
        for box in self.uncovered_image_boxes:
            if len(box) != 4 or not all(math.isfinite(v) for v in box) or box[2] <= box[0] or box[3] <= box[1]:
                raise ValueError("Uncovered image boxes must be finite nonempty rectangles")

    @classmethod
    def from_page(cls, page, text: str) -> "NativeTextSignals":
        """Measure image regions not covered by readable embedded text.

        Geometry is sampled, not semantic image classification. Separate small
        images must not collectively demand whole-page OCR. They remain unresolved,
        never declared decorative or irrelevant. Use text-line rather than paragraph
        boxes: paragraph whitespace cannot certify raster text coverage.
        """
        import pymupdf as fitz
        rect = page.rect
        images = []
        for info in page.get_image_info():
            box = fitz.Rect(info['bbox']) * page.rotation_matrix
            if not all(math.isfinite(v) for v in box):
                raise ValueError('Invalid image geometry')
            box &= rect
            if not box.is_empty:
                images.append(box)
        if not images:
            # The common native-only path needs no second text extraction or grid.
            return cls(len(text), sum(c.isalnum() for c in text), text.count('\ufffd'),
                       largest_uncovered_image_fraction=0.0)
        blocks = [fitz.Rect(line['bbox']) * page.rotation_matrix
                  for block in page.get_text('dict', flags=fitz.TEXTFLAGS_TEXT)['blocks']
                  if block['type'] == 0 for line in block['lines']
                  if any(c.isalnum() for span in line['spans'] for c in span['text'])]
        uncovered = set()
        image_cells = [set() for _ in images]
        image_bounds = [tuple(box) for box in images]
        text_bounds = [tuple(box) for box in blocks]
        grid = 32
        for y in range(grid):
            for x in range(grid):
                px = rect.x0 + (x + .5) * rect.width / grid
                py = rect.y0 + (y + .5) * rect.height / grid
                covering = [i for i, (x0, y0, x1, y1) in enumerate(image_bounds)
                            if x0 <= px < x1 and y0 <= py < y1]
                if covering and not any(x0 <= px < x1 and y0 <= py < y1
                                        for x0, y0, x1, y1 in text_bounds):
                    uncovered.add((x, y))
                    for i in covering:
                        image_cells[i].add((x, y))
        # Merge touching/overlapping image bounds conservatively. A scanned region
        # split into image tiles must not evade OCR simply because each tile is small.
        groups = []
        for box, cells in zip(images, image_cells):
            group_boxes, group_cells = [box], set(cells)
            changed = True
            while changed:
                changed = False
                for i in range(len(groups) - 1, -1, -1):
                    other_boxes, other_cells = groups[i]
                    if any(a.x0 <= b.x1 and b.x0 <= a.x1 and a.y0 <= b.y1 and b.y0 <= a.y1
                           for a in group_boxes for b in other_boxes):
                        group_boxes.extend(other_boxes)
                        group_cells.update(other_cells)
                        groups.pop(i)
                        changed = True
            groups.append((group_boxes, group_cells))
        unresolved_boxes = tuple(tuple(box) for box, cells in zip(images, image_cells)
                                 if cells or not any(block.contains(box) for block in blocks))
        return cls(len(text), sum(c.isalnum() for c in text), text.count('\ufffd'),
                   uncovered_image_fraction=len(uncovered) / (grid * grid),
                   largest_uncovered_image_fraction=max((len(cells) for _, cells in groups), default=0) / (grid * grid),
                   uncovered_image_boxes=unresolved_boxes)

    @classmethod
    def from_text(cls, text: str, *, extraction_error: bool = False) -> "NativeTextSignals":
        return cls(
            native_text_chars=len(text),
            alphanumeric_chars=sum(character.isalnum() for character in text),
            replacement_chars=text.count("\ufffd"),
            extraction_error=extraction_error,
        )


@dataclass(frozen=True)
class OCRSelectionPolicy:
    min_native_text_chars: int = 80
    min_alphanumeric_ratio: float = 0.20
    max_replacement_ratio: float = 0.02
    max_uncovered_image_fraction: float = 0.10

    def __post_init__(self) -> None:
        if self.min_native_text_chars < 0:
            raise ValueError("min_native_text_chars cannot be negative")
        for name, value in (
            ("min_alphanumeric_ratio", self.min_alphanumeric_ratio),
            ("max_replacement_ratio", self.max_replacement_ratio),
            ("max_uncovered_image_fraction", self.max_uncovered_image_fraction),
        ):
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class OCRDecision:
    should_ocr: bool
    native_text_reliable: bool
    reason_codes: tuple[str, ...]
    image_review_required: bool = False


def decide_ocr(
    signals: NativeTextSignals,
    policy: OCRSelectionPolicy = OCRSelectionPolicy(),
    *,
    force_ocr: bool = False,
    suppress_ocr: bool = False,
) -> OCRDecision:
    """Return a deterministic decision with stable, machine-readable reasons."""
    if force_ocr and suppress_ocr:
        raise ValueError("force_ocr and suppress_ocr cannot both be true")
    if suppress_ocr:
        return OCRDecision(False, False, ("MANUAL_SUPPRESS",))
    if force_ocr:
        return OCRDecision(True, False, ("MANUAL_FORCE",))

    reasons: list[str] = []
    if signals.extraction_error:
        reasons.append("NATIVE_EXTRACTION_ERROR")
    largest_image = (signals.uncovered_image_fraction if signals.largest_uncovered_image_fraction is None
                     else signals.largest_uncovered_image_fraction)
    if largest_image > policy.max_uncovered_image_fraction:
        reasons.append("UNREAD_IMAGE_CONTENT_WITH_NATIVE_TEXT")
    if signals.native_text_chars < policy.min_native_text_chars:
        reasons.append("LOW_NATIVE_TEXT")
    if signals.native_text_chars:
        alphanumeric_ratio = signals.alphanumeric_chars / signals.native_text_chars
        replacement_ratio = signals.replacement_chars / signals.native_text_chars
        if alphanumeric_ratio < policy.min_alphanumeric_ratio:
            reasons.append("LOW_ALPHANUMERIC_RATIO")
        if replacement_ratio > policy.max_replacement_ratio:
            reasons.append("HIGH_REPLACEMENT_CHARACTER_RATIO")

    should_ocr = bool(reasons)
    image_review = not should_ocr and bool(signals.uncovered_image_boxes or signals.uncovered_image_fraction)
    return OCRDecision(
        should_ocr=should_ocr,
        native_text_reliable=not should_ocr,
        reason_codes=tuple(reasons) if reasons else (
            ("NATIVE_TEXT_RELIABLE", "SMALL_RASTER_REGIONS_DEFERRED") if image_review else ("NATIVE_TEXT_RELIABLE",)),
        image_review_required=image_review,
    )
