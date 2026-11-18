"""Score facts (step 5) against the answer key's facts, then print the drawings-vs-reports comparison.

    python validation/score_facts.py <project> <project_id> [api] [version]

A key fact [page or [pages], topic, value] is found when a fact that passed its checks is on the same page of the
same file, has the topic and the value (numbers within 0.5%; text: the key is contained in the value
read). A fact on that page with the topic but another value is WRONG. Facts on keyed pages that are not in
the key are listed as extras (the key is not complete, so they are not counted wrong).
"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from devlogin import get_json  # noqa: E402  logs in as the dev admin (scripts/seed_dev.py)
from pipeline.fact_read import text_key  # noqa: E402  same folding of code names as the compare


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def pages_of(page):
    return page if isinstance(page, list) else [page]


def same(f, value):
    if isinstance(value, (int, float)) and f["value_num"] is not None:
        return abs(f["value_num"] - value) <= 0.005 * max(abs(value), 1e-9)
    return text_key(value) in text_key(f["value_text"])


def main(project, pid, api="http://localhost:8002", version=None):
    ver = f"?version={version}" if version else ""   # default: the newest extracted version
    key = yaml.safe_load((ROOT / "fixtures" / "answer_keys" / f"{project}.yaml").read_text(encoding="utf-8"))
    facts = get_json(api, f"/projects/{pid}/facts{ver}")
    total = {"key": 0, "found": 0, "wrong": 0}
    for name, k in key["files"].items():
        if not k.get("facts"):
            continue
        mine = [f for f in facts if f["file_name"] == name]
        good = [f for f in mine if f["ok"]]
        used, out, found = set(), [], 0
        for page, topic, value in k["facts"]:
            hit = next((f for f in good if f["page"] in pages_of(page) and f["topic"] == topic and same(f, value)), None)
            if hit:
                used.add(hit["id"]); found += 1; continue
            other = [f for f in mine if f["page"] in pages_of(page) and f["topic"] == topic]
            if other:
                total["wrong"] += 1
                out.append(f"  WRONG  p{page} {topic}: want {value}, got "
                           + "; ".join(f"{o['value_text']!r}={o['value_num']} ok={o['ok']} {o['info'].get('checks') or ''}" for o in other))
            else:
                out.append(f"  MISSED p{page} {topic} {value}")
        pages = {x for p, _, _ in k["facts"] for x in pages_of(p)}
        keyed = {(x, t) for p, t, _ in k["facts"] for x in pages_of(p)}
        for f in good:
            if f["page"] in pages and f["id"] not in used and (f["page"], f["topic"]) not in keyed:
                out.append(f"  extra  p{f['page']} {f['topic']} = {f['value_text']!r} ({f['condition'] or '-'}) <- {f['quote'][:70]!r}")
        bad = [f for f in mine if not f["ok"]]
        total["key"] += len(k["facts"]); total["found"] += found
        print(f"{name}: found {found}/{len(k['facts'])}; facts read {len(mine)} (ok {len(good)}, failed checks {len(bad)})")
        print("\n".join(out))
        for f in bad:
            print(f"  check  p{f['page']} {f['topic']} {f['value_text']!r}: {f['info'].get('checks')}")
    print(f"TOTAL found {total['found']}/{total['key']}, wrong {total['wrong']}")
    print("\nDRAWINGS vs REPORTS")
    docs = {d["id"]: d for d in get_json(api, f"/projects/{pid}/documents{ver}")}
    for c in get_json(api, f"/projects/{pid}/facts/compare{ver}"):
        dv = ", ".join(sorted({f["value_text"] for f in c["drawing"]})) or "-"
        rv = "  ".join(f"{docs[r['document']]['date']}: {', '.join(sorted({f['value_text'] for f in r['facts']}))}"
                       for r in c["reports"])
        print(f"  {c['status']:<15} {c['topic']:<26} drawings {dv:<22} {rv}")


if __name__ == "__main__":
    main(*sys.argv[1:])
