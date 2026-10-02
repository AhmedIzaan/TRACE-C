#!/usr/bin/env python3
"""Export optional native-text diagnostics; not used as benchmark truth."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Optional

import pymupdf as fitz


def build_suggestions(manifest_path: Path, workspace: Path) -> list[dict]:
    entries = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    suggestions = []
    documents: dict[Path, fitz.Document] = {}
    try:
        for entry in entries:
            if entry["benchmark_role"] != "NATIVE_TEXT_CONTROL":
                continue
            source_pdf = Path(entry["source_pdf"])
            if not source_pdf.is_absolute():
                source_pdf = workspace / source_pdf
            source_pdf = source_pdf.resolve()
            document = documents.setdefault(source_pdf, fitz.open(source_pdf))
            page = document.load_page(entry["page_number"] - 1)
            blocks = page.get_text("blocks", sort=True)
            page_suggestions = []
            for block_index, block in enumerate(blocks):
                x0, y0, x1, y1, text, *_ = block
                rotated_rect = fitz.Rect(x0, y0, x1, y1) * page.rotation_matrix
                x0, y0, x1, y1 = rotated_rect
                normalized = " ".join(text.split())
                if not normalized:
                    continue
                seed = f"{entry['benchmark_page_id']}:{block_index}:{normalized}"
                page_suggestions.append({
                    "suggestion_id": "native-" + hashlib.sha256(seed.encode()).hexdigest()[:20],
                    "text": normalized,
                    "polygon_pdf": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                    "source": "NATIVE_PDF_TEXT_SUGGESTION",
                    "review_status": "UNVERIFIED",
                })
            suggestions.append({
                "benchmark_page_id": entry["benchmark_page_id"],
                "suggestions": page_suggestions,
            })
    finally:
        for document in documents.values():
            document.close()
    return suggestions


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("benchmarks/ocr/benchmark_manifest.jsonl"))
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("outputs/ocr_native_text_suggestions.jsonl"))
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    suggestions = build_suggestions(args.manifest, args.workspace)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in suggestions),
        encoding="utf-8",
    )
    print(f"Wrote native-text suggestions for {len(suggestions)} control pages")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
