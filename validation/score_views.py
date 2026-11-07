"""Score the sheet read's views against the answer key's views.

    python validation/score_views.py <project> <pdf>

Reads cache/sheet_read/<project>/pNN.json. A key view is found when a read view on the same page has
the same label (or, for unlabelled views, the same title start). Its box is right when IoU >= 0.5.
"""
import json
import re
import sys
from pathlib import Path

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parents[1]
IOU_OK = 0.5


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def iou(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return inter / (area(a) + area(b) - inter) if inter else 0.0


def match(want, reads):
    if want["label"] is not None:
        hits = [r for r in reads if norm(r["label"]) == norm(want["label"])]
    else:
        hits = [r for r in reads if norm(want["title"])[:12] and norm(want["title"])[:12] in norm(r["title"])]
    if len(hits) > 1:   # same label twice on a sheet: take the best box
        hits.sort(key=lambda r: -iou(r["pct"], want["box"]))
    return hits[0] if hits else None


def main(project, pdf_path):
    key = yaml.safe_load((ROOT / "fixtures" / "answer_keys" / f"{project}.yaml").read_text(encoding="utf-8"))
    views = next(f["views"] for f in key["files"].values() if f.get("views"))
    pdf = pymupdf.open(pdf_path)
    tot = {"views": 0, "found": 0, "title": 0, "box": 0, "extra": 0}
    for n in sorted({v["page"] for v in views}):
        W, H = pdf[n - 1].rect.width, pdf[n - 1].rect.height   # as displayed
        ans = json.loads((ROOT / "cache" / "sheet_read" / project / f"p{n:02d}.json").read_text(encoding="utf-8"))
        reads = [{**r, "pct": [r["box"][0] / W * 100, r["box"][1] / H * 100, r["box"][2] / W * 100, r["box"][3] / H * 100]}
                 for r in ans["regions"] if r["kind"] == "view" and r["box"]]
        used, lines = set(), []
        for w in (v for v in views if v["page"] == n):
            r = match(w, reads)
            tot["views"] += 1
            if not r:
                lines.append(f"    MISSING {w['label']} {w['title']}"); continue
            used.add(id(r))
            t = norm(w["title"]) == norm(r["title"]) if w["title"] else not r["title"]
            o = iou(r["pct"], w["box"])
            tot["found"] += 1; tot["title"] += t; tot["box"] += o >= IOU_OK
            if not t or o < IOU_OK:
                lines.append(f"    {w['label']} {w['title']}: title {'ok' if t else repr(r['title'])}, box IoU {o:.2f}")
        extra = [r for r in reads if id(r) not in used]
        tot["extra"] += len(extra)
        lines += [f"    EXTRA {r['label']} {r['title']}" for r in extra]
        print(f"p{n}: {sum(1 for v in views if v['page'] == n)} views")
        print("\n".join(lines) if lines else "    all ok")
    v = tot["views"]
    print(f"views {v}: found {tot['found']}/{v}, title {tot['title']}/{v}, box IoU>={IOU_OK} {tot['box']}/{v}, extra {tot['extra']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
