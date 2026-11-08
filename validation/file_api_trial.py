"""Trial: Gemini File API. Upload a drawing PDF once, then ask the sheet-read question about single
pages of it (PDF page at high media resolution, native text layer included by Gemini).

    python validation/file_api_trial.py <project> <pdf> <pages, e.g. 24,34> [--page]

--page sends each sheet as its own 1-page PDF (inline, no upload) instead of the whole uploaded PDF.

Answers go to cache/file_api/<project>/pNN.json next to the image+quarters answers in
cache/sheet_read/<project>/, and a short comparison is printed (with token use).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.gemini import Gemini  # noqa: E402
from pipeline.sheet_read import SheetRead  # noqa: E402

PROMPT = """You are reading ONE construction drawing sheet for a building-department plan reviewer:
page {page} of the attached PDF. Look only at that page.

Return:
- summary: 2-4 sentences on what this sheet actually contains (kind of sheet, main views, schedules, notes topics, key values).
- title_block: fields exactly as printed in this sheet's own title block (null if not printed or not legible).
  seal = true only if a professional seal/stamp is on the sheet; seal_expiry as printed on the seal.
- regions: every distinct region on the sheet: each view/detail/section/plan/elevation (label = its id as
  printed, e.g. "3" or "A"; title; scale), each notes block, table/schedule, legend, key plan, title block,
  seal, revision block, and every embedded image/photo/map/pasted scan. box = [ymin, xmin, ymax, xmax] in
  0-1000 on the page, tight around the region. description: what it shows in one or two sentences, with the
  main sizes, materials and values printed in it.
- missing_text: EVERY piece of text on the page that is NOT in the PDF's text layer: lettering drawn as
  lines, text inside images or scans, stamps, handwriting. One entry per line as printed. Copy exactly;
  skip anything you cannot read with certainty; never guess. box as above.
Do not invent anything that is not visible."""


def upload(client, pdf, out):
    meta = out / "file.json"
    if meta.exists():
        f = json.loads(meta.read_text())
        try:
            return client.files.get(name=f["name"])
        except Exception:
            pass
    f = client.files.upload(file=pdf, config={"mime_type": "application/pdf"})
    meta.write_text(json.dumps({"name": f.name, "uri": f.uri}))
    print("uploaded", f.name, f.size_bytes, "bytes")
    return f


def words(texts):
    return set(re.findall(r"[a-z0-9#/\"'-]{3,}", " ".join(texts).lower()))


def one_page(pdf, n):
    import pymupdf
    src, doc = pymupdf.open(pdf), pymupdf.open()
    doc.insert_pdf(src, from_page=n - 1, to_page=n - 1)
    return doc.tobytes(garbage=3, deflate=True)


def main(project, pdf, pages, single=False):
    from google.genai import types
    out = ROOT / "cache" / "file_api" / project
    out.mkdir(parents=True, exist_ok=True)
    g = Gemini(); g._connect()
    f = None if single else upload(g.client, pdf, out)
    config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=SheetRead,
                                         media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH)
    for n in pages:
        path = out / f"{'page_' if single else ''}p{n:02d}.json"
        if not path.exists():
            if single:
                contents = [types.Part.from_bytes(data=one_page(pdf, n), mime_type="application/pdf"), PROMPT.format(page=1)]
            else:
                contents = [f, PROMPT.format(page=n)]
            r = g.client.models.generate_content(model=g.model, contents=contents, config=config)
            u = r.usage_metadata
            path.write_text(json.dumps({"usage": {"prompt": u.prompt_token_count, "cached": u.cached_content_token_count,
                                                  "output": u.candidates_token_count},
                                        "answer": r.parsed.model_dump()}, indent=1, ensure_ascii=False), encoding="utf-8")
        new = json.loads(path.read_text(encoding="utf-8"))
        old = json.loads((ROOT / "cache" / "sheet_read" / project / f"p{n:02d}.json").read_text(encoding="utf-8"))
        a = new["answer"]
        print(f"\np{n} tokens {new['usage']}")
        for side, x in (("file api", a), ("ours", old)):
            tb = x["title_block"]
            views = [r for r in x["regions"] if r["kind"] == "view"]
            print(f"  {side:8} {tb['sheet_number']} / {tb['sheet_title']} | seal {tb['seal']} {tb['seal_expiry']} | "
                  f"{tb['date']} | regions {len(x['regions'])}, views {len(views)}, missing_text {len(x['missing_text'])}")
            print("           views:", "; ".join(f"{v['label']} {v['title']}" for v in views)[:300])
        wa, wo = words(t["text"] for t in a["missing_text"]), words(t["text"] for t in old["missing_text"])
        print(f"  missing_text words: file api {len(wa)}, ours {len(wo)}, shared {len(wa & wo)}")
        da = words(r["description"] for r in a["regions"]); do = words(r["description"] for r in old["regions"])
        print(f"  description words: file api {len(da)}, ours {len(do)}, shared {len(da & do)}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3].split(",")], "--page" in sys.argv)
