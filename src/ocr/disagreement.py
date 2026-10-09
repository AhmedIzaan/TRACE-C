"""Conservative spatial comparison of primary and secondary OCR hypotheses."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass
from typing import Iterable

from .models import OCRToken
from .regions import DocumentRegion, RegionType
from .tiling import polygon_overlap


_UNITS = re.compile(r"\b(?:psf|psi|ksf|ksi|pcf|ft|feet|foot|inch(?:es)?|in|mm|cm|mpa|kpa|oc|o\.c\.|class)\b", re.I)
_CRITERIA = re.compile(r"\b(?:bearing|footing|embedment|compaction|seismic|settlement|groundwater|reinforcement|concrete|slab|minimum|maximum|allowable)\b", re.I)
_CLASSIFICATION_CODE = re.compile(r"(?:[A-F]|GW|GP|GM|GC|SW|SP|SM|SC|ML|CL|OL|MH|CH|OH|PT)", re.I)


def normalize_reading(text: str) -> str:
    """Only case and whitespace vary; numbers, punctuation and units stay exact."""
    return " ".join(text.casefold().split())


def is_critical_reading(text: str) -> bool:
    return bool(re.search(r"\d|[#@%′″'\"]", text) or _UNITS.search(text)
                or re.search(r'\b(?:not|no|except|unless|minimum|maximum|shall|must|only)\b', text, re.I)
                or _CLASSIFICATION_CODE.fullmatch(text.strip()))


def confidence_sufficient(tokens, config):
    """Apply each threshold at the recognizer's actual token granularity.

    A line-level score cannot be fabricated into word scores. For a word
    recognizer, ordinary words do not inherit a neighboring number's threshold.
    """
    return all(t.confidence >= (config.critical_confidence_threshold
               if is_critical_reading(t.text) else config.low_confidence_threshold)
               for t in tokens)


@dataclass(frozen=True)
class ComparisonConfig:
    low_confidence_threshold: float = 0.90
    critical_confidence_threshold: float = 0.95
    polygon_containment_threshold: float = 0.30
    check_critical_regions: bool = True

    def __post_init__(self) -> None:
        for name in ("low_confidence_threshold", "critical_confidence_threshold", "polygon_containment_threshold"):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 < value <= 1:
                raise ValueError(f"{name} must be in (0, 1]")
        if self.critical_confidence_threshold < self.low_confidence_threshold:
            raise ValueError("Critical confidence cannot be lower than ordinary confidence")

    @property
    def config_id(self) -> str:
        return "comparison-config-" + hashlib.sha256(
            json.dumps(asdict(self), sort_keys=True).encode()
        ).hexdigest()[:20]


def selection_reasons(
    region: DocumentRegion, tokens: Iterable[OCRToken], config: ComparisonConfig,
    *, forced: bool = False,
) -> tuple[str, ...]:
    values = tuple(tokens)
    reasons = []
    if forced:
        reasons.append("EXPLICIT_REGION_SELECTION")
    if not values:
        reasons.append("EMPTY_PRIMARY_REGION")
    if any(token.confidence < config.low_confidence_threshold for token in values):
        reasons.append("LOW_PRIMARY_CONFIDENCE")
    if any(is_critical_reading(token.text) and token.confidence < config.critical_confidence_threshold for token in values):
        reasons.append("LOW_CONFIDENCE_CRITICAL_READING")
    if config.check_critical_regions and (
        region.region_type == RegionType.TABLE_OR_SCHEDULE
        or any(is_critical_reading(token.text) or _CRITERIA.search(token.text) for token in values)
    ):
        reasons.append("CRITICAL_OR_HIGH_VALUE_REGION")
    return tuple(reasons)


def _reading(tokens: tuple[OCRToken, ...]) -> str:
    # Group words into geometric rows: word top edges can jitter within one line.
    # This lets a primary line be compared with multiple secondary word boxes.
    rows: list[list[OCRToken]] = []
    for token in sorted(tokens, key=lambda value: (value.bbox_pdf[1], value.bbox_pdf[0], value.token_id)):
        x1, y1, x2, y2 = token.bbox_pdf
        center_y = (y1 + y2) / 2
        row = next((row for row in rows if abs(
            center_y - sum((item.bbox_pdf[1] + item.bbox_pdf[3]) / 2 for item in row) / len(row)
        ) <= min(y2 - y1, min(item.bbox_pdf[3] - item.bbox_pdf[1] for item in row)) * 0.5), None)
        if row is None:
            rows.append([token])
        else:
            row.append(token)
    return " ".join(
        token.text for row in rows for token in sorted(row, key=lambda value: (value.bbox_pdf[0], value.token_id))
    )


def compare_region_tokens(
    region: DocumentRegion, primary: Iterable[OCRToken], secondary: Iterable[OCRToken],
    config: ComparisonConfig, *, secondary_failed: bool = False,
) -> tuple[dict, ...]:
    left, right = tuple(primary), tuple(secondary)
    if {token.engine for token in left} & {token.engine for token in right}:
        raise ValueError("Secondary agreement requires an independent OCR engine")
    values = left + right
    if len({token.token_id for token in values}) != len(values):
        raise ValueError("Comparison token IDs must be unique across engines")
    for token in values:
        if (token.document_id, token.page_number, token.region_id) != (
            region.document_id, region.page_number, region.region_id
        ):
            raise ValueError("Comparison token region provenance disagrees")
    parents = list(range(len(values)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first: int, second: int) -> None:
        a, b = find(first), find(second)
        parents[max(a, b)] = min(a, b)

    # Link opposite engines only. A line can align with several words, but repeated
    # identical values at distant locations never agree just because text matches.
    for i, primary_token in enumerate(left):
        for j, secondary_token in enumerate(right, start=len(left)):
            # A tall/overlapping secondary box must not bridge neighboring lines
            # into one transitive component. Require a corresponding vertical band.
            a, b = primary_token.bbox_pdf, secondary_token.bbox_pdf
            ah, bh = a[3] - a[1], b[3] - b[1]
            vertical = max(0., min(a[3], b[3]) - max(a[1], b[1]))
            if (max(ah, bh) > 2.5 * min(ah, bh)
                    or vertical < .5 * min(ah, bh)
                    or abs((a[1] + a[3] - b[1] - b[3]) / 2) > .5 * max(ah, bh)):
                continue
            _, containment = polygon_overlap(primary_token.polygon_pdf, secondary_token.polygon_pdf)
            if containment >= config.polygon_containment_threshold:
                union(i, j)
    groups: dict[int, list[int]] = {}
    for index in range(len(values)):
        groups.setdefault(find(index), []).append(index)
    decisions = []
    for _, indices in sorted(groups.items()):
        primary_tokens = tuple(values[index] for index in indices if index < len(left))
        secondary_tokens = tuple(values[index] for index in indices if index >= len(left))
        primary_text, secondary_text = _reading(primary_tokens), _reading(secondary_tokens)
        critical = is_critical_reading(primary_text) or is_critical_reading(secondary_text)
        normalized_primary, normalized_secondary = normalize_reading(primary_text), normalize_reading(secondary_text)
        primary_confidence = min((token.confidence for token in primary_tokens), default=None)
        secondary_confidence = min((token.confidence for token in secondary_tokens), default=None)
        if secondary_failed:
            agreement, reason, action = "SECONDARY_FAILED", "SECONDARY_OCR_FAILED", "ABSTAIN"
        elif not primary_tokens:
            agreement, reason, action = "SECONDARY_ONLY", "UNCONFIRMED_SECONDARY_TEXT", "REVIEW"
        elif not secondary_tokens:
            agreement, reason, action = "PRIMARY_ONLY", "SECONDARY_DID_NOT_CONFIRM", "REVIEW"
        elif normalized_primary == normalized_secondary:
            if not confidence_sufficient(primary_tokens, config) or not confidence_sufficient(secondary_tokens, config):
                agreement, reason, action = "AGREEMENT", "LOW_CONFIDENCE_CRITICAL_READING" if critical else "LOW_CONFIDENCE_READING", "REVIEW"
            else:
                agreement, reason, action = "AGREEMENT", "EXACT_NORMALIZED_AGREEMENT", "KEEP_PRIMARY"
        else:
            agreement, reason, action = "DISAGREEMENT", "CRITICAL_READING_CONFLICT" if critical else "TEXT_CONFLICT", "REVIEW"
        payload = {
            "region_id": region.region_id, "document_id": region.document_id,
            "page_number": region.page_number, "region_type": region.region_type.value,
            "primary_token_ids": [token.token_id for token in primary_tokens],
            "secondary_token_ids": [token.token_id for token in secondary_tokens],
            "primary_text": primary_text, "secondary_text": secondary_text,
            "normalized_primary": normalized_primary, "normalized_secondary": normalized_secondary,
            "primary_confidence": primary_confidence, "secondary_confidence": secondary_confidence,
            "critical": critical, "agreement": agreement, "review_action": action,
            "reason_code": reason,
            "unconfirmed_primary_token_ids": [t.token_id for t in primary_tokens] if action != 'KEEP_PRIMARY' else [],
            "low_confidence_secondary_token_ids": [t.token_id for t in secondary_tokens
                if not confidence_sufficient((t,), config)],
            "next_action": ('NONE' if action == 'KEEP_PRIMARY' else
                'RETRY_BACKEND' if secondary_failed else
                'RELOCALIZE_MISSING_TEXT' if not secondary_tokens else
                'REVIEW_SOURCE_CONFLICT' if normalized_primary != normalized_secondary else
                'REVIEW_LOW_CONFIDENCE_CONTEXT'),
            "chosen_token_ids": [token.token_id for token in primary_tokens] if action == "KEEP_PRIMARY" else [],
            "polygon_pdf": [list(point) for point in region.polygon_pdf],
            "primary_engines": sorted({token.engine for token in primary_tokens}),
            "secondary_engines": sorted({token.engine for token in secondary_tokens}),
        }
        payload["comparison_id"] = "comparison-" + hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest()[:20]
        decisions.append(payload)
    if not values:
        payload = {"region_id": region.region_id, "document_id": region.document_id,
                   "page_number": region.page_number, "region_type": region.region_type.value,
                   "primary_token_ids": [], "secondary_token_ids": [], "chosen_token_ids": [],
                   "primary_text": "", "secondary_text": "", "normalized_primary": "",
                   "normalized_secondary": "", "primary_confidence": None, "secondary_confidence": None,
                   "critical": False, "agreement": "SECONDARY_FAILED" if secondary_failed else "NO_TEXT",
                   "review_action": "ABSTAIN", "reason_code": "NO_CONFIRMABLE_TEXT",
                   "polygon_pdf": [list(point) for point in region.polygon_pdf],
                   "primary_engines": [], "secondary_engines": []}
        payload["comparison_id"] = "comparison-" + hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:20]
        decisions.append(payload)
    return tuple(decisions)
