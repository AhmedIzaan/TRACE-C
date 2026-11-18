from xml.sax.saxutils import escape as e

W, H = 1400, 1800
INK, MUTED, LINE, BLUE = "#161616", "#525252", "#8d8d8d", "#0f62fe"
TINT = {1: "#edf5ff", 2: "#f2f4f8", 3: "#edf5ff", 4: "#f2f4f8"}
out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="IBM Plex Sans, Segoe UI, Arial, sans-serif">',
       '<defs>'
       '<marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#525252"/></marker>'
       '<marker id="k" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#161616"/></marker>'
       '<marker id="b" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#0f62fe"/></marker>'
       '</defs>',
       f'<rect width="{W}" height="{H}" fill="#ffffff"/>']


def text(x, y, s, size=15, weight=400, fill=INK, anchor="start"):
    out.append(f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{e(s)}</text>')


def box(x, y, w, h, title, lines, planned=False):
    dash = ' stroke-dasharray="7 5"' if planned else ""
    out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" fill="#ffffff" stroke="{LINE if planned else INK}" stroke-width="1.5"{dash}/>')
    text(x + 14, y + 30, title, 16, 600, MUTED if planned else INK)
    for i, line in enumerate(lines):
        text(x + 14, y + 56 + i * 20, line, 13.5, 400, MUTED)


def arrow(x1, y1, x2, y2, color=MUTED, marker="a", width=2.0):
    out.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{color}" stroke-width="{width}" marker-end="url(#{marker})"/>')


X0, X1 = 250, 1290


def layer(n, y, h, title, sub):
    out.append(f'<rect x="{X0}" y="{y}" width="{X1 - X0}" height="{h}" fill="{TINT[n]}"/>')
    out.append(f'<rect x="{X0}" y="{y}" width="6" height="{h}" fill="{BLUE}"/>')
    text(X0 + 24, y + 34, f"{n}   {title}", 19, 600)
    text(X0 + 24, y + 58, sub, 14, 400, MUTED)


def row(y, items, h=124, arrows=True):
    n, gap = len(items), 34
    w = (X1 - X0 - 48 - gap * (n - 1)) / n
    for i, (title, lines, planned) in enumerate(items):
        x = X0 + 24 + i * (w + gap)
        box(x, y, w, h, title, lines, planned)
        if i and arrows:
            arrow(x - gap + 4, y + h / 2, x - 5, y + h / 2)


text(40, 54, "TRACE-C system architecture", 30, 600)
text(40, 84, "AI-assisted plan review for US county building departments. The AI suggests; county staff decide.", 16, 400, MUTED)

y1 = 120
layer(1, y1, 230, "Input: county applicant portal", "Applicants apply online; documents are checked before anything is read")
row(y1 + 82, [("Application form", ["The county's own form,", "saves as you type"], False),
              ("Document uploads", ["Large PDFs go straight", "to storage, per slot"], False),
              ("Intake checks", ["Text layer, sheet size,", "bookmarks, seals"], False),
              ("Certify and submit", ["Typed signature,", "record number issued"], False)])

y2 = 400
layer(2, y2, 420, "Extraction: a fixed stage on every submission", "Rules read what they can; Gemini reads drawings and values; rules check every Gemini answer against the page")
row(y2 + 82, [("Pages and OCR", ["PyMuPDF text,", "Tesseract OCR (rules)"], False),
              ("Document types", ["Drawings, geotech,", "calculations (rules)"], False),
              ("Drawing sheets", ["Gemini reads each sheet;", "rules check it"], False),
              ("Report sections", ["Outline and cited", "reports (rules)"], False),
              ("Facts", ["Gemini reads values;", "each found in source"], False)])
arrow((X0 + X1) / 2, y2 + 82 + 124 + 4, (X0 + X1) / 2, y2 + 252, INK, "k", 2)
text(X0 + 24, y2 + 268, "Stored for the agents (PostgreSQL and object storage)", 15, 600, BLUE)
row(y2 + 282, [("Evidence", ["Text and regions with", "boxes, page images"], False),
               ("Structure", ["Sheets, views, notes,", "refs, sections"], False),
               ("Tree index", ["PageIndex-style map", "with summaries"], False),
               ("Facts", ["Values traced to", "page, box and quote"], False),
               ("Version changes", ["What changed since", "the last version"], False)], h=116, arrows=False)

y3 = 870
layer(3, y3, 410, "Agent workflow: set up per county", "Each county arranges its own agents and the points where people step in")
row(y3 + 82, [("Workflow builder", ["County admins arrange", "agents and people (React Flow)"], False),
              ("Workflow runner", ["Runs the steps, waits", "for reviewers, resumes"], False),
              ("AI review agents", ["LangGraph + Gemini;", "drawings, geotech, calcs, codes"], False)])
arrow(X1 - 24 - 150, y3 + 82 + 124 + 4, X1 - 24 - 150, y3 + 248, INK, "k", 2)
text(X0 + 24, y3 + 264, "How each agent works", 15, 600, BLUE)
row(y3 + 278, [("Find where to look", ["Through the tree", "index and facts"], False),
               ("Re-read the region", ["The crop at high", "resolution, with Gemini"], False),
               ("Check", ["Against the report, calcs", "and the code library"], False),
               ("Write a finding", ["With evidence, code", "section and reasoning"], False)], h=108)

y4 = 1320
layer(4, y4, 230, "Review: county staff decide", "Every finding is confirmed, edited or dismissed by a person; fixed issues close on resubmission")
row(y4 + 82, [("Findings with evidence", ["Boxed on the sheet,", "quote, code section"], False),
              ("Reviewer decisions", ["Confirm, edit or", "dismiss each finding"], False),
              ("Corrections letter", ["Built from confirmed", "findings, sent out"], False),
              ("Approval", ["The county issues", "its decision"], False)])

for ya, yb in ((y1 + 230, y2), (y2 + 420, y3), (y3 + 410, y4)):
    arrow((X0 + X1) / 2, ya + 3, (X0 + X1) / 2, yb - 3, INK, "k", 2.5)

lx = X1 + 48
w4 = (X1 - X0 - 48 - 34 * 3) / 4
cx = X0 + 24 + 2 * (w4 + 34) + w4 / 2
out.append(f'<path d="M {cx:.0f} {y4 + 82 + 124} V {y4 + 222} H {lx} V {y1 + 82 + 62} H {X1 - 22}" fill="none" stroke="{BLUE}" stroke-width="2.5" marker-end="url(#b)"/>')
out.append(f'<text transform="translate({lx + 24},{(y1 + y4) / 2 + 60}) rotate(-90)" font-size="15" font-weight="600" fill="{BLUE}" text-anchor="middle">Resubmission: a new version, compared with the last</text>')

yf = 1610
out.append(f'<rect x="{X0}" y="{yf}" width="{X1 - X0}" height="150" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>')
text(X0 + 24, yf + 34, "Platform foundation (under every layer)", 19, 600)
cw = (X1 - X0 - 48) / 6
for i, (title, a, b) in enumerate([("PostgreSQL", "each county's data", "kept apart"), ("Object storage", "PDFs and", "page images"),
                                   ("Job queue", "Redis and", "background workers"), ("Security", "roles, MFA,", "activity log, backups"),
                                   ("Code library", "section numbers and", "our own summaries"), ("Usage and emails", "AI cost per county,", "status emails")]):
    x = X0 + 24 + i * cw
    text(x, yf + 82, title, 15.5, 600)
    text(x, yf + 106, a, 13.5, 400, MUTED)
    text(x, yf + 126, b, 13.5, 400, MUTED)


def person(y, name, role):
    out.append(f'<circle cx="58" cy="{y - 14}" r="10" fill="none" stroke="{INK}" stroke-width="2"/>')
    out.append(f'<path d="M 40 {y + 16} Q 58 {y - 6} 76 {y + 16}" fill="none" stroke="{INK}" stroke-width="2"/>')
    text(92, y - 6, name, 16, 600)
    text(92, y + 16, role, 13, 400, MUTED)


text(40, 150, "PEOPLE", 13, 600, MUTED)
person(y1 + 144, "Applicant", "applies, resubmits")
person(y3 + 144, "County admin", "sets up the county")
person(y4 + 144, "Reviewers", "staff and outside")
person(yf + 80, "Platform admin", "creates counties")
for yy in (y1 + 144, y3 + 144, y4 + 144):
    arrow(214, yy, X0 + 18, yy, LINE, "a", 1.5)

out.append("</svg>")
open(r"C:\Users\User\Desktop\Work\sem 7\FYP\docs\poster\architecture.svg", "w", encoding="utf-8").write("\n".join(out))
print("ok")
