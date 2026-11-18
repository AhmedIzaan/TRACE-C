"""Score table reads (Region info.table) against the answer key's index and tables.

    python validation/score_tables.py <project> <project_id> [api]

Sheet index: each key row (number, title) must be a row of the read index table, matched on normalised
text. Tables: the read table on the same page whose title matches; every key row must be read exactly
(normalised cells, in order).
"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from devlogin import get_json  # noqa: E402  logs in as the dev admin (scripts/seed_dev.py)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def main(project, pid, api="http://localhost:8002"):
    key = yaml.safe_load((ROOT / "fixtures" / "answer_keys" / f"{project}.yaml").read_text(encoding="utf-8"))
    name, k = next((n, f) for n, f in key["files"].items() if f.get("index") or f.get("tables"))
    regions = get_json(api, f"/projects/{pid}/regions?kind=table")
    read = [(r["page"], r["info"]["table"]) for r in regions if r["file_name"] == name and r["info"].get("table")]
    if k.get("index"):
        ix = k["index"]
        cands = [t for pg, t in read if pg == ix["page"]]
        rows = {norm(" ".join(r)) for t in cands for r in t["rows"]}
        miss = [r for r in ix["rows"] if not any(x.startswith(norm(r[0] + r[1])) for x in rows)]   # read may add OMIT
        print(f"index p{ix['page']}: rows {len(ix['rows']) - len(miss)}/{len(ix['rows'])}")
        for r in miss:
            print(f"  MISSED {r[0]} {r[1]}")
    for want in k.get("tables", []):
        t = next((t for pg, t in read if pg == want["page"] and norm(want["title"])[:20] in norm(t["title"])), None)
        if not t:
            print(f"table p{want['page']} {want['title']}: NOT FOUND"); continue
        got = [[norm(c) for c in r] for r in t["rows"]]
        ok = sum([norm(c) for c in r] in got for r in want["rows"])
        print(f"table p{want['page']} {want['title']}: rows {ok}/{len(want['rows'])}, cells grounded "
              f"{t['cells_grounded']}/{t['cells']}")
        for r in want["rows"]:
            if [norm(c) for c in r] not in got:
                print(f"  want {r}\n  read {t['rows']}")


if __name__ == "__main__":
    main(*sys.argv[1:])
