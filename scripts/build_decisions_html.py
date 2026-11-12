"""Build docs/decisions.html from docs/DECISIONS.md.

The page lets the founders pick options, mark decisions to discuss, and write comments.
State is saved in the browser and can be exported/imported as JSON to share.
Re-run after editing DECISIONS.md:  python scripts/build_decisions_html.py
"""
import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "DECISIONS.md"
OUT = ROOT / "docs" / "decisions.html"
TEMPLATE = ROOT / "scripts" / "decisions_template.html"

HEAD = re.compile(r"^\*\*([A-Z]\d+)\. (✅|⬜) (.+?)\*\*(.*)$")
GROUP = re.compile(r"^### ([A-Z])\. (.+)$")
TAG = re.compile(r"\*\(([^)]*(?:\([^)]*\)[^)]*)*)\)\*")


def inline(md, ids):
    s = html.escape(md, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*([^*]+?)\*(?![\w*])", r"<i>\1</i>", s)
    return re.sub(r"\b([A-O]\d{1,2})\b", lambda m: f'<a href="#{m[1]}" class="ref">{m[1]}</a>' if m[1] in ids else m[1], s)


def tree(lines):
    """Bullet lines → [{text, kids}] with two levels of nesting kept."""
    items, stack = [], []
    for line in lines:
        if not line.strip():
            continue
        m = re.match(r"^( *)- (.*)$", line)
        if m:
            depth = len(m[1]) // 2
            node = {"text": m[2], "kids": []}
            stack = stack[:depth]
            (stack[-1]["kids"] if stack else items).append(node)
            stack.append(node)
        elif stack:
            indent = len(line) - len(line.lstrip())
            stack[min(max(0, (indent - 2) // 2), len(stack) - 1)]["text"] += " " + line.strip()
        else:
            items.append({"text": line.strip(), "kids": []})
    return items


def split_inline(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [x for x in out + [cur.strip()] if x]


def option(node, ids):
    text = node["text"]
    tags = TAG.findall(text)
    body = TAG.sub("", text).strip()
    m = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", body)
    if m:
        label, desc = m[1].rstrip(":").strip(), m[2]
    else:
        m = re.match(r"^([^:]{2,60}):\s*(.*)$", body)
        label, desc = (m[1], m[2]) if m else (body, "")
    desc = desc.strip().lstrip(":").strip()
    label = label.rstrip(".")
    return {
        "label": inline(label, ids),
        "desc": inline(desc, ids),
        "tags": [inline(t, ids) for t in tags],
        "rec": any(t.lower().startswith("recommended") or " recommended" in t.lower() and "not recommended" not in t.lower() for t in tags),
        "chosen": any("chosen" in t.lower() for t in tags),
        "kids": [inline(k["text"], ids) for k in node["kids"]],
    }


def parse():
    text = SRC.read_text(encoding="utf-8")
    intro, part3 = text.split("## Part 3. Decisions", 1)
    part3 = part3.split("## Part 4.", 1)[0]
    ids = set(re.findall(r"^\*\*([A-Z]\d+)\. ", part3, re.M))
    groups, cur, dec, body = [], None, None, []

    def close():
        if not dec:
            return
        info, opts, multi = [], [], False
        for item in tree(body):
            m = re.match(r"^(?:\*\*)?([A-Z][A-Za-z ]+?)(\s*\([^)]*\))?:(?:\*\*)?\s*(.*)$", item["text"])
            label = m[1] if m else ""
            if label == "Options":
                multi = bool(m[2] and "pick" in m[2].lower())
                kids = item["kids"] or [{"text": t, "kids": []} for t in split_inline(m[3])]
                opts = [option(k, ids) for k in kids]
            else:
                info.append({"label": label, "text": inline(m[3] if m else item["text"], ids),
                             "kids": [inline(k["text"], ids) for k in item["kids"]]})
        for i in info:  # "Recommended: A, B and C" written as a line instead of tags
            if i["label"] == "Recommended":
                for o in opts:
                    o["rec"] = o["rec"] or re.sub(r"<.*?>| /.*", "", o["label"]).strip() in i["text"]
        dec.update(info=info, options=opts, multi=multi)
        cur["decisions"].append(dec)

    for line in part3.splitlines():
        g = GROUP.match(line)
        h = HEAD.match(line)
        if g or h or line.startswith("---"):
            close()
            dec, body = None, []
        if g:
            cur = {"id": g[1], "title": g[2], "decisions": []}
            groups.append(cur)
        elif h:
            rest = h[4].strip()
            choice = re.match(r"^—\s*\*(.+?)\*\s*\(?([\d-]*)\)?", rest)
            dec = {"id": h[1], "decided": h[2] == "✅", "title": inline(h[3], ids),
                   "note": inline(rest, ids) if rest and not choice else "",
                   "choice": choice[1] if choice else "", "date": choice[2] if choice else ""}
        elif dec is not None and not line.startswith("### Index") and not line.startswith("|"):
            body.append(line)
    close()

    vision = intro.split("## Part 1.", 1)[1] if "## Part 1." in intro else ""
    return groups, vision


def md_block(md):
    """Small markdown → HTML for the Part 1–2 intro (headings, lists, tables, code)."""
    out, in_list, in_code, table = [], False, False, []

    def flush_table():
        nonlocal table
        if table:
            rows = [r for r in table if not re.match(r"^\|[-| ]+\|$", r)]
            cells = [[inline(c.strip(), set()) for c in r.strip("|").split("|")] for r in rows]
            out.append("<table><tr>" + "".join(f"<th>{c}</th>" for c in cells[0]) + "</tr>" +
                       "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in cells[1:]) + "</table>")
            table = []

    lines = md.splitlines()
    for k, line in enumerate(lines):
        prev = lines[k - 1] if k else ""
        if line.startswith("```"):
            out.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if line.startswith("|"):
            table.append(line)
            continue
        flush_table()
        if re.match(r"^\s*- ", line):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(re.sub(r'^\s*- ', '', line), set())}</li>")
            continue
        if in_list and not line.startswith("  "):
            out.append("</ul>")
            in_list = False
        if in_list:
            out[-1] = out[-1][:-5] + " " + inline(line.strip(), set()) + "</li>"
        elif line.startswith("### "):
            out.append(f"<h3>{inline(line[4:], set())}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{inline(line[3:], set())}</h2>")
        elif line.startswith("> ") and prev.startswith("> ") and out[-1].startswith("<blockquote>"):
            out[-1] = out[-1][:-13] + " " + inline(line[2:], set()) + "</blockquote>"
        elif line.startswith("> "):
            out.append(f"<blockquote>{inline(line[2:], set())}</blockquote>")
        elif re.match(r"^\d+\. ", line):
            out.append(f"<p>{inline(line, set())}</p>")
        elif line.strip() and line.strip() != "---":
            if prev.strip() and out and out[-1].startswith("<p>"):
                out[-1] = out[-1][:-4] + " " + inline(line.strip(), set()) + "</p>"
            else:
                out.append(f"<p>{inline(line, set())}</p>")
    flush_table()
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def main():
    groups, vision = parse()
    data = {"groups": groups, "vision": md_block("## Part 1." + vision)}
    page = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    OUT.write_text(page, encoding="utf-8")
    n = sum(len(g["decisions"]) for g in groups)
    print(f"{OUT.relative_to(ROOT)}: {len(groups)} groups, {n} decisions, "
          f"{sum(1 for g in groups for d in g['decisions'] if not d['options'])} without options")


if __name__ == "__main__":
    main()
