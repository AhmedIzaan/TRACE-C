"""Build the demo's sample files (T10.8): the PDFs a one-click demo account may upload, and their manifest, in cache/demo_samples/.

    python scripts/make_demo_samples.py <folder with the Oaks files>
    (e.g. output/trace-c-e2e/oaks-bundle-20261129-2209/oaks-objects)

Every model answer for these exact files is already in cache/gemini (and their OCR in cache/ocr), so processing them makes no model call;
the API refuses any other upload from a demo account (app/demo_samples.py). They are the WHOLE original files, byte for byte: a cut of a
drawing set changes the prompts of its fact reads (each note's id counts through the whole set, and its text depends on the set's other
sheet numbers), so a 20-page cut would miss the cache (measured 2026-12-03: sheet reads all hit, 5 of 6 fact reads missed). Each file
is checked against its known SHA-256 so a look-alike copy is never used. Python 3, standard library only. cache/ is git-ignored: the
samples travel in the demo bundle (scripts/demo_bundle.py), not in git.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "cache" / "demo_samples"
SAMPLES = [
    {"source": "01_drawings.pdf", "file": "Oaks-Stairway-drawing-set.pdf", "title": "Drawing set: Oaks Stairway and Overlook",
     "slot": "drawings", "project": "Oaks Stairway and Overlook", "pages": 44,
     "sha256": "fd34e8fee8"},
    {"source": "04_geotech_report.pdf", "file": "Oaks-Stairway-geotechnical-report.pdf", "title": "Geotechnical report: Oaks Stairway and Overlook",
     "slot": "geotech_report", "project": "Oaks Stairway and Overlook", "pages": 22,
     "sha256": "f81f03ab2e"},
]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    source = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for s in SAMPLES:
        path = source / s["source"]
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if not digest.startswith(s["sha256"]):
            sys.exit(f"{path} is not the cached file (sha256 {digest[:10]}, expected {s['sha256']}...).")
        shutil.copyfile(path, OUT / s["file"])
        manifest.append({**{k: s[k] for k in ("file", "title", "slot", "project", "pages")}, "size": len(data), "sha256": digest})
        print(f"{s['file']}: {s['pages']} pages, {len(data) / 1e6:.1f} MB")
    (OUT / "manifest.json").write_text(json.dumps({"samples": manifest}, indent=1), encoding="utf-8")
    print(f"written: {OUT / 'manifest.json'}")


if __name__ == "__main__":
    main()
