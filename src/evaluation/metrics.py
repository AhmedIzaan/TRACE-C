"""Dependency-light OCR metrics with explicit denominators and no guessed truth."""
from __future__ import annotations

from collections import Counter
import math
import re


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def edit_distance(a, b) -> int:
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def sequences(text: str) -> dict:
    # Preserve signs, punctuation, decimal places and digit grouping. Reference
    # lists must match in order; unrelated dates/numbers cannot repair a bad value.
    return {
        "numbers": re.findall(r"(?<!\w)[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", text),
        "units": re.findall(r"\b(?:psf|psi|ksi|ksf|pcf|kpa|mpa|g|ft|feet|foot|inches|inch|in|mm|cm|percent)\b|%", text.casefold()),
        "symbols": re.findall(r"[#@%′″'\"±≤≥]", text),
        "qualifiers": re.findall(r"\b(?:at least|not less than|minimum|maximum|shall not|shall|must|allowable)\b", text.casefold()),
    }


def ratio(numerator: int | float, denominator: int | float):
    return numerator / denominator if denominator else None


def text_scores(reference: str, prediction: str) -> dict:
    left, right = normalize(reference), normalize(prediction)
    before, after = sequences(reference), sequences(prediction)
    result = {"character_errors": edit_distance(left, right), "reference_characters": len(left),
              "word_errors": edit_distance(left.split(), right.split()), "reference_words": len(left.split()),
              "exact": left == right}
    for name in before:
        result[name + "_eligible"] = bool(before[name])
        result[name + "_exact"] = before[name] == after[name]
    result["critical_eligible"] = any(before.values())
    result["critical_exact"] = before == after
    return result


def polygon_iou(first, second) -> float:
    """Convex quadrilateral IoU using polygon clipping, not bounding-box IoU."""
    def area(poly):
        return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                       for i in range(len(poly)))) / 2 if len(poly) >= 3 else 0
    def cross(a, b, p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    orientation = sum(second[i][0] * second[(i + 1) % len(second)][1] - second[(i + 1) % len(second)][0] * second[i][1] for i in range(len(second)))
    sign = 1 if orientation >= 0 else -1
    output = list(first)
    for i, a in enumerate(second):
        b = second[(i + 1) % len(second)]
        source, output = output, []
        if not source:
            break
        previous = source[-1]
        for current in source:
            prev_side, side = sign * cross(a, b, previous), sign * cross(a, b, current)
            if (side >= 0) != (prev_side >= 0):
                fraction = prev_side / (prev_side - side)
                output.append((previous[0] + fraction * (current[0] - previous[0]), previous[1] + fraction * (current[1] - previous[1])))
            if side >= 0:
                output.append(current)
            previous = current
    intersection = area(output)
    union = area(first) + area(second) - intersection
    return max(0., min(1., intersection / union)) if union else 0.


def summarize(rows: list[dict]) -> dict:
    eligible = [r for r in rows if r.get("status") == "SCORED"]
    result = {"attempts": len(rows), "scored": len(eligible), "statuses": dict(Counter(r["status"] for r in rows)),
              "cer": ratio(sum(r["character_errors"] for r in eligible), sum(r["reference_characters"] for r in eligible)),
              "wer": ratio(sum(r["word_errors"] for r in eligible), sum(r["reference_words"] for r in eligible)),
              "text_exact": ratio(sum(r["exact"] for r in eligible), len(eligible)),
              "mean_polygon_iou": ratio(sum(r["polygon_iou"] for r in eligible), len(eligible)),
              "localized_detection_recall": ratio(sum(r["detected"] for r in eligible), len(eligible))}
    for name in ("numbers", "units", "symbols", "qualifiers", "critical"):
        subset = [r for r in eligible if r[name + "_eligible"]]
        result[name] = {"support": len(subset), "exact_match": ratio(sum(r[name + "_exact"] for r in subset), len(subset))}
    confidence_rows = [r for r in eligible if r.get("confidence") is not None]
    bins, ece, total = [], 0., len(confidence_rows)
    for i in range(10):
        values = [r for r in confidence_rows if min(int(r["confidence"] * 10), 9) == i]
        if not values:
            continue
        mean = sum(r["confidence"] for r in values) / len(values)
        accuracy = sum(r["exact"] for r in values) / len(values)
        ece += abs(mean - accuracy) * len(values) / total
        bins.append({"lower": i / 10, "upper": (i + 1) / 10, "support": len(values), "mean_confidence": mean, "exact_accuracy": accuracy})
    result["confidence"] = {"support": total, "brier": ratio(sum((r["confidence"] - r["exact"]) ** 2 for r in confidence_rows), total),
                            "ece": ece if total else None, "bins": bins,
                            "meaning": "Minimum token score vs whole-crop exact transcription; diagnostic, not calibrated probability"}
    result["timing"] = {"inference_seconds": sum(r.get("inference_seconds", 0) for r in rows),
                        "process_peak_rss_bytes": max((r.get("process_peak_rss_bytes", 0) for r in rows), default=0),
                        "memory_scope": "Cumulative process high-water RSS, not per-page incremental/model memory"}
    return result


def threshold_grid(rows: list[dict], thresholds=(.90, .95, .98, 1.0), minimum_accepted=299) -> dict:
    """Development-only diagnostic: never silently install a new production policy.

    With zero errors, 299 independent successes provide a one-sided 95% lower
    bound exceeding 99%. Crop samples are correlated; the bound is diagnostic.
    """
    eligible = [r for r in rows if r.get("status") == "SCORED" and r["critical_eligible"]]
    values = [r for r in eligible if r.get("confidence") is not None]
    table = []
    for threshold in thresholds:
        accepted = [r for r in values if r["confidence"] >= threshold]
        errors = sum(not r["critical_exact"] for r in accepted)
        table.append({"threshold": threshold, "accepted": len(accepted), "critical_errors": errors,
                      "coverage": ratio(len(accepted), len(eligible)), "exact_accuracy": ratio(len(accepted) - errors, len(accepted)),
                      "zero_error_95_lower_bound": math.pow(.05, 1 / len(accepted)) if accepted and not errors else None})
    passing = [r for r in table if r["accepted"] >= minimum_accepted and not r["critical_errors"]]
    return {"critical_support": len(eligible), "scored_confidence_support": len(values), "grid": table, "minimum_accepted": minimum_accepted,
            "selected_threshold": passing[0]["threshold"] if passing else None,
            "status": "PROVISIONAL_DEVELOPMENT_ONLY" if passing else "INSUFFICIENT_SAFE_SUPPORT",
            "production_policy_changed": False}
