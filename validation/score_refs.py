"""Score drawing references against the answer key (refs, refs_complete_pages, discipline_refs, not_refs).

    python validation/score_refs.py <project> <project_id> [api] [version]

A key ref is found when a stored reference on the same page names the same sheet and detail (each
stored ref is used once). Then its outcome is checked: expect (view / sheet / not_in_set /
detail_missing) and to_page. On complete pages any stored sheet ref not in the key is an extra.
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


def status(r):
    """Outcome of a stored ref. New refs carry info.status; old rule refs only have resolved."""
    if r["info"].get("status"):
        return r["info"]["status"]
    if not r["resolved"]:
        return "not_in_set"
    return "view" if r["detail"] else "sheet"


def main(project, pid, api="http://localhost:8002", version=None):
    key = yaml.safe_load((ROOT / "fixtures" / "answer_keys" / f"{project}.yaml").read_text(encoding="utf-8"))
    name, k = next((n, f) for n, f in key["files"].items() if f.get("refs"))
    links = get_json(api, f"/projects/{pid}/links?kind=reference" + (f"&version={version}" if version else ""))
    links = [r for r in links if r["file_name"] == name]
    sheet_refs = [r for r in links if r["info"].get("drawn_as") != "discipline" and r["target"]]
    used, out = set(), []
    t = {"refs": 0, "found": 0, "outcome": 0}
    for w in k["refs"]:
        t["refs"] += 1
        hit = next((r for r in sheet_refs if id(r) not in used and r["page"] == w["page"]
                    and norm(r["target"]) == norm(w["sheet"]) and norm(r["detail"]) == norm(w["detail"])), None)
        label = f"p{w['page']} {w['detail'] or '-'}/{w['sheet']}"
        if not hit:
            out.append(f"  MISSED  {label} ({w['expect']})"); continue
        used.add(id(hit)); t["found"] += 1
        ok = status(hit) == w["expect"] and (hit["to_page"] == w["to_page"] or w["expect"] == "not_in_set")
        t["outcome"] += ok
        if not ok:
            out.append(f"  WRONG   {label}: want {w['expect']}->{w['to_page']}, got {status(hit)}->{hit['to_page']}")
    complete = set(k.get("refs_complete_pages", []))
    extra = [r for r in sheet_refs if r["page"] in complete and id(r) not in used]
    out += [f"  EXTRA   p{r['page']} {r['text']!r} -> {r['detail'] or '-'}/{r['target']}" for r in extra]
    bad = [r for r in sheet_refs for n in k.get("not_refs", []) if r["page"] == n["page"] and norm(r["target"]) == norm(n["sheet"])]
    out += [f"  NOT-REF p{r['page']} {r['text']!r}" for r in bad]
    disc = []
    for d in k.get("discipline_refs", []):
        got = sum(1 for r in links if r["page"] == d["page"] and r["info"].get("drawn_as") == "discipline")
        disc.append(got == d["count"])
        if got != d["count"]:
            out.append(f"  DISC    p{d['page']}: want {d['count']}, got {got}")
    print("\n".join(out))
    n = t["refs"]
    print(f"refs {n}: found {t['found']}/{n}, outcome right {t['outcome']}/{n}, extra on complete pages {len(extra)}, "
          f"not-refs hit {len(bad)}, discipline pages right {sum(disc)}/{len(disc)}")


if __name__ == "__main__":
    main(*sys.argv[1:])
