"""Cut each fixture project into standard slot PDFs (outside the repo).

Usage: python scripts/make_packages.py <pdfs root> <packages root> [project ...]
Reads fixtures/submissions/<project>.yaml; writes <packages root>/<project>/NN_<slot>.pdf + package.yaml.
"""
import sys
from pathlib import Path

import pymupdf
import yaml

ROOT = Path(__file__).resolve().parents[1]


def pages(spec):
    first, _, last = str(spec).partition("-")
    return int(first), int(last or first)


def build(name, pdfs, packages):
    spec = yaml.safe_load((ROOT / "fixtures" / "submissions" / f"{name}.yaml").read_text(encoding="utf-8"))
    out = packages / name
    out.mkdir(parents=True, exist_ok=True)
    sources = {k: pymupdf.open(pdfs / v) for k, v in spec["sources"].items()}
    files = []
    for n, slot in enumerate(spec["slots"], 1):
        first, last = pages(slot["pages"])
        part = pymupdf.open()
        source = sources[slot["source"]]
        part.insert_pdf(source, from_page=first - 1, to_page=last - 1)
        toc = [[lvl, title, page - first + 1] for lvl, title, page in source.get_toc() if first <= page <= last]
        if toc:
            top = min(lvl for lvl, _, _ in toc)
            toc = [[lvl - top + 1, title, page] for lvl, title, page in toc]
            fixed = [toc[0][:2] + [toc[0][2]]]
            for lvl, title, page in toc[1:]:
                fixed.append([min(lvl, fixed[-1][0] + 1), title, page])
            part.set_toc(fixed)
        file = out / f"{n:02d}_{slot['slot']}.pdf"
        part.save(file, garbage=3, deflate=True)
        files.append({"file": file.name, "slot": slot["slot"], "note": slot.get("note")})
        print(f"{name}: {file.name} pages {first}-{last}")
    (out / "package.yaml").write_text(yaml.safe_dump({"project": spec["project"], "files": files}, sort_keys=False), encoding="utf-8")


if __name__ == "__main__":
    pdfs, packages = Path(sys.argv[1]), Path(sys.argv[2])
    for project in sys.argv[3:] or ["oaks", "sgrcg", "tide"]:
        build(project, pdfs, packages)
