"""Auditable policy for deciding when native PDF text requires OCR fallback."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class NativeTextSignals:
    native_text_chars: int
    alphanumeric_chars: int
    replacement_chars: int = 0
    extraction_error: bool = False

    def __post_init__(self) -> None:
        if min(self.native_text_chars, self.alphanumeric_chars, self.replacement_chars) < 0:
            raise ValueError("Native-text signal counts cannot be negative")
        if self.alphanumeric_chars > self.native_text_chars:
            raise ValueError("alphanumeric_chars cannot exceed native_text_chars")
        if self.replacement_chars > self.native_text_chars:
            raise ValueError("replacement_chars cannot exceed native_text_chars")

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

    def __post_init__(self) -> None:
        if self.min_native_text_chars < 0:
            raise ValueError("min_native_text_chars cannot be negative")
        for name, value in (
            ("min_alphanumeric_ratio", self.min_alphanumeric_ratio),
            ("max_replacement_ratio", self.max_replacement_ratio),
        ):
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class OCRDecision:
    should_ocr: bool
    native_text_reliable: bool
    reason_codes: tuple[str, ...]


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
    return OCRDecision(
        should_ocr=should_ocr,
        native_text_reliable=not should_ocr,
        reason_codes=tuple(reasons) if reasons else ("NATIVE_TEXT_RELIABLE",),
    )
