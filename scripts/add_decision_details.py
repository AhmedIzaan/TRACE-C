"""Insert Context / Implications / Hard to change later into docs/DECISIONS.md (idempotent)."""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from decision_details import D

p = pathlib.Path(__file__).resolve().parent.parent / "docs" / "DECISIONS.md"
lines = p.read_text(encoding="utf-8").splitlines()
head = re.compile(r"^\*\*([A-Z]\d+)\. ")
end = re.compile(r"^(\*\*[A-Z]\d+\. |### |---|## )")
out, i, done, missing = [], 0, 0, set(D)
while i < len(lines):
    m = head.match(lines[i])
    if not m:
        out.append(lines[i]); i += 1; continue
    j = i + 1
    while j < len(lines) and not end.match(lines[j]):
        j += 1
    block = lines[i:j]
    did = m[1]
    missing.discard(did)
    if did in D and not any(l.startswith("- Context:") for l in block):
        ctx, imps, (lvl, why) = D[did]
        add = [f"- Context: {ctx}", "- Implications:"] + [f"  - {x}" for x in imps] + \
              [f"- Hard to change later: **{lvl}**" + (f". {why}" if why else "")]
        k = next((n for n, l in enumerate(block) if l.startswith("- Options")), None)
        if k is None:
            k = len(block)
            while k > 1 and not block[k - 1].strip():
                k -= 1
        block = block[:k] + add + block[k:]
        done += 1
    out.extend(block)
    i = j
p.write_text("\n".join(out) + "\n", encoding="utf-8")
print("inserted", done, "| ids without a decision:", sorted(missing))
