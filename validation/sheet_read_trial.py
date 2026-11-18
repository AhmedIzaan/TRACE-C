"""Trial of the Gemini sheet read (pipeline/sheet_read.py) on one project's drawing set.

    python validation/sheet_read_trial.py <project> <pdf> <project_id> [pages, e.g. 4,24,34]

Pages and our text come from the running API (API env var, default http://localhost:8001).
Per sheet it saves the answer (cache/sheet_read/<project>/pNN.json) and an image with the boxes drawn
(pNN.png), then compares with the answer key (number, title, seal) and with Tesseract's text.
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.sheet_read import read_sheet  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from devlogin import get_json  # noqa: E402  logs in as the dev admin (scripts/seed_dev.py)

API = os.environ.get("API", "http://localhost:8002")
COLOURS = {"view": (0, 0.4, 1), "notes": (0, 0.6, 0), "table": (0.6, 0, 0.8), "legend": (0.9, 0.5, 0),
           "title_block": (0.8, 0, 0), "seal": (1, 0, 0.5), "image": (0, 0.7, 0.7)}


def get(path):
    return get_json(API, path)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def draw(pdf_page, ans, path):
    """Boxes are in the page as displayed (rotation applied); drawing needs the unrotated frame."""
    m = pdf_page.derotation_matrix
    for r in ans["regions"]:
        if r["box"]:
            c = COLOURS.get(r["kind"], (0.5, 0.5, 0.5))
            pdf_page.draw_rect(pymupdf.Rect(r["box"]) * m, color=c, width=3)
            pdf_page.insert_text(pymupdf.Point(r["box"][0] + 4, r["box"][1] + 22) * m,
                                 f"{r['kind']} {r['label'] or ''} {r['title'] or ''}"[:60],
                                 fontsize=18, color=c, rotate=pdf_page.rotation)
    for t in ans["missing_text"]:
        if t["box"]:
            pdf_page.draw_rect(pymupdf.Rect(t["box"]) * m, color=(1, 0.6, 0), width=1.5)
    pdf_page.get_pixmap(matrix=pymupdf.Matrix(0.6, 0.6)).save(path)


def main(project, pdf_path, project_id, only=None):
    out = ROOT / "cache" / "sheet_read" / project
    out.mkdir(parents=True, exist_ok=True)
    key = yaml.safe_load((ROOT / "fixtures" / "answer_keys" / f"{project}.yaml").read_text(encoding="utf-8"))
    fname, kf = next((n, f) for n, f in key["files"].items() if f.get("sheets"))
    want = {s["page"]: s for s in kf["sheets"]}
    pdf = pymupdf.open(pdf_path)
    files = {f["id"]: f["name"] for f in get(f"/projects/{project_id}")["files"]}
    pages = [p for p in get(f"/projects/{project_id}/pages") if files.get(p["file_id"]) == fname]
    gemini = Gemini()
    ok = {"number": 0, "title": 0, "seal": 0}
    for p in pages:
        if only and p["number"] not in only:
            continue
        detail = get(f"/pages/{p['id']}")
        lines = [{**l, "src": b["source"]} for b in detail["blocks"] for l in b["lines"]]
        ans = read_sheet(gemini, pdf[p["number"] - 1], p, [l for l in lines if l["src"] != "ocr"], tag=project)
        if not ans:
            print(f"p{p['number']}: no answer"); continue
        (out / f"p{p['number']:02d}.json").write_text(json.dumps(ans, indent=1, ensure_ascii=False), encoding="utf-8")
        draw(pymupdf.open(pdf_path)[p["number"] - 1], ans, out / f"p{p['number']:02d}.png")
        tb, w = ans["title_block"], want.get(p["number"], {})
        hits = {"number": norm(tb["sheet_number"]) == norm(w.get("number")),
                "title": norm(w.get("title"))[:15] in norm(tb["sheet_title"]),
                "seal": tb["seal"] == w.get("seal")}
        for k in ok:
            ok[k] += hits[k]
        ocr = " ".join(l["text"] for l in lines if l["src"] == "ocr").lower()
        gem = " ".join(t["text"] for t in ans["missing_text"]).lower()
        tess_words = set(re.findall(r"[a-z]{4,}", ocr))
        gem_words = set(re.findall(r"[a-z]{4,}", gem))
        kinds = {}
        for r in ans["regions"]:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        print(f"p{p['number']} {tb['sheet_number']} / {tb['sheet_title']} | " + " ".join(f"{k}:{'ok' if v else 'WRONG'}" for k, v in hits.items())
              + f" | regions {kinds} | missing_text {len(ans['missing_text'])} lines; "
              f"Tesseract words {len(tess_words)}, Gemini words {len(gem_words)}, shared {len(tess_words & gem_words)}")
        print("    summary:", ans["summary"][:300])
    n = sum(1 for p in pages if not only or p["number"] in only)
    print("title block:", {k: f"{v}/{n}" for k, v in ok.items()})


if __name__ == "__main__":
    only = {int(x) for x in sys.argv[4].split(",")} if len(sys.argv) > 4 else None
    main(sys.argv[1], sys.argv[2], sys.argv[3], only)
