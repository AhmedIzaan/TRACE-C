"""Trial: run a drawing set through PageIndex cloud and see what it gives back.

    python validation/pageindex_trial.py <project> <pdf>            # submit (once), fetch, save
    python validation/pageindex_trial.py <project> --compare         # compare with our answer key

The key is read from FYP/.env (PAGEINDEX_API_KEY). Outputs go to cache/pageindex/<project>/;
a file already submitted is never submitted again (doc_id kept in meta.json).
"""
import json
import re
import sys
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def out_dir(project):
    d = ROOT / "cache" / "pageindex" / project
    d.mkdir(parents=True, exist_ok=True)
    return d


def save(d, name, data):
    (d / name).write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


def fetch(project, pdf):
    from pageindex import PageIndexClient
    client = PageIndexClient(index="cloud")
    d = out_dir(project)
    meta_path = d / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    if not meta.get("doc_id"):
        t = time.time()
        meta = {**client.submit_document(pdf), "file": Path(pdf).name, "submitted": time.ctime()}
        save(d, "meta.json", meta)
        print("submitted", meta["doc_id"])
    while True:
        doc = client.get_document(meta["doc_id"])
        if doc["status"] in ("completed", "failed"):
            break
        print("status", doc["status"]); time.sleep(20)
    meta["document"] = doc
    save(d, "meta.json", meta)
    print("document", {k: doc.get(k) for k in ("status", "pageNum", "name")})
    if doc["status"] != "completed":
        return
    doc_id = meta["doc_id"]
    save(d, "tree.json", client.get_tree(doc_id, node_summary=True, include_text=True))
    save(d, "ocr_page.json", client.get_ocr(doc_id, format="page"))
    pages = client.get_page_content(doc_id, f"1-{doc['pageNum']}")
    save(d, "page_content.json", pages)
    # A few layout blocks, to see what position data comes back.
    ids = re.findall(r'"(?:block_id|id)":\s*"([^"]+)"', json.dumps(pages))[:5]
    save(d, "blocks_sample.json", [client.get_block(doc_id, b) for b in ids])
    print("saved to", d)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def compare(project):
    d = out_dir(project)
    key = yaml.safe_load((ROOT / "fixtures" / "answer_keys" / f"{project}.yaml").read_text(encoding="utf-8"))
    ocr = json.loads((d / "ocr_page.json").read_text(encoding="utf-8"))
    tree = json.loads((d / "tree.json").read_text(encoding="utf-8"))
    entries = ocr.get("result") or []
    text = {}
    for e in entries:
        n = e.get("page_index") or e.get("page")
        text[int(n)] = norm(e.get("markdown") or e.get("text") or json.dumps(e))
    titles = norm(json.dumps(tree.get("result")))
    for fname, f in key["files"].items():
        sheets = f.get("sheets") or []
        if not sheets:
            continue
        hit_n = hit_t = in_tree = 0
        miss = []
        for s in sheets:
            t = text.get(s["page"], "")
            a, b = norm(s["number"]) in t, norm(s["title"])[:20] in t
            hit_n += a; hit_t += b
            in_tree += norm(s["number"]) in titles
            if not (a and b):
                miss.append(f"p{s['page']} {s['number']} {s['title']} (number {'ok' if a else 'MISSING'}, title {'ok' if b else 'MISSING'})")
        print(f"{fname}: {len(sheets)} sheets | OCR has number {hit_n}, title {hit_t} | number in tree {in_tree}")
        for m in miss:
            print("   ", m)
        for r in f.get("references") or []:
            t = text.get(r["page"], "")
            print("    ref", f"p{r['page']}", r.get("text"), "->", "found" if norm(r.get("text"))[:12] in t else "NOT in OCR")


if __name__ == "__main__":
    if sys.argv[2] == "--compare":
        compare(sys.argv[1])
    else:
        fetch(sys.argv[1], sys.argv[2])
