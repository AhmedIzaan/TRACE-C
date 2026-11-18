"""Builds docs/poster/TRACE-C_Poster_Answers.docx (answers to the FYP poster checklist, with images)."""
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt

HERE = Path(__file__).parent
doc = Document()
doc.styles["Normal"].font.name = "Calibri"
doc.styles["Normal"].font.size = Pt(11)


def h(text, level=1):
    doc.add_heading(text, level)


def p(text, bold_lead=None):
    para = doc.add_paragraph()
    if bold_lead:
        para.add_run(bold_lead).bold = True
    para.add_run(text)


def bullets(items):
    for it in items:
        if isinstance(it, tuple):
            para = doc.add_paragraph(style="List Bullet")
            para.add_run(it[0]).bold = True
            para.add_run(it[1])
        else:
            doc.add_paragraph(it, style="List Bullet")


def image(name, caption, width=6.3):
    doc.add_picture(str(HERE / name), width=Inches(width))
    cap = doc.add_paragraph(caption)
    cap.runs[0].italic = True


doc.add_heading("TRACE-C FYP Poster: Checklist Answers", 0)
p("AI-assisted plan review for US county building departments. The AI checks structural drawings and "
  "geotechnical reports against each other and against building codes; county staff confirm every finding.")

# 1
h("1. Team details")
p("To be filled in by the team.")
t = doc.add_table(rows=1, cols=2)
t.style = "Table Grid"
t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Full name", "Roll number"
for _ in range(3):
    r = t.add_row().cells
    r[0].text, r[1].text = "", ""
p("")
p("", "Supervisor: ")
p("", "Co-supervisor (if any): ")

# 2
h("2. Current implementation status")
h("Working", 2)
bullets([
    ("PDF intake: ", "files upload straight to storage, per document slot; each file is checked for a text layer, "
                     "sheet size, bookmarks, sheet numbers and seals."),
    ("Extraction pipeline: ", "page reading and OCR; document types (drawings, geotech, calculations); drawing sheets "
                              "(numbers, titles, title blocks, seals, views, notes, tables, cross-sheet references); "
                              "report sections and citations; facts such as bearing pressure and site class, each with "
                              "its source page and location."),
    ("Document versions: ", "every upload is stored by content fingerprint; extraction keeps each version, so results "
                            "trace to the exact file."),
    ("Six review agents: ", "cross-sheet references, seals and digital signatures, cited reports, drawings vs "
                            "geotechnical reports (bearing pressure, seismic values, footing sizes), completeness of the "
                            "set, and the sheet index. Every finding links back to its evidence."),
    ("Evidence viewer for staff: ", "findings, sheets, references, notes, reports, design values and a drawings-vs-"
                                    "reports comparison, each opening the page with the source boxed."),
    ("AI cost control: ", "every Gemini call is logged, rate-limited and cached."),
    ("County platform: ", "separate data for each county, roles, MFA login, invitations, full activity log, backups, "
                          "permit types from templates (forms and required documents), code library (section numbers "
                          "and our own summaries), county settings and record numbering."),
    ("Applicant portal: ", "county landing page and applicant login, a step-by-step application form that saves as you "
                           "type, document uploads, and submission with certification and a record number."),
])
h("Planned", 2)
bullets([
    "Intake screen and the workflow runner (staff tasks and queues).",
    "Review decisions on findings: confirm, edit or dismiss, with comments and markup.",
    "Corrections letter, resubmission, version comparison and approval.",
    "Agent improvements and behaviour tuning; code-section checks; house permits.",
    "Finishing phase 1: demo county, security hardening, accessibility.",
    "Visual agent workflow builder for each county; county pilot.",
])

# 3
h("3. Project timeline and iterations")
rows = [
    ("1", "Research and datasets", "Sep – Oct 2026", "Problem study; real US permit sets collected"),
    ("2", "Extraction pipeline and first checks", "Late Oct – 8 Nov 2026", "Pages and OCR, document types, drawing sheets, report sections, facts; first drawing-vs-geotech checks"),
    ("3", "Agents, versions, backups", "12 Nov 2026", "Checks moved into review agents with stored findings; document versions; nightly backups"),
    ("4", "Platform foundation", "12 – 13 Nov 2026", "Separate data per county, roles, MFA, activity log"),
    ("5", "County setup and applicant portal", "13 – 22 Nov 2026", "Permit templates, code library, settings; application form, uploads, submit"),
    ("6", "Intake and workflow runner", "22 – 26 Nov 2026", "Processing and intake screen; workflow runner, staff tasks and queues"),
    ("7", "Review workspace", "26 Nov – 1 Dec 2026", "Findings review and decisions, comments, markup on the drawings"),
    ("8", "Corrections, resubmission, approval", "1 – 7 Dec 2026", "Corrections letter; applicant resubmits; versions compared; approval"),
    ("9", "Agent improvements, code checks, houses", "Jan – Feb 2027", "Agent improvements and behaviour tuning; code-section checks; house permits"),
    ("10", "Finish phase 1", "Mar 2027", "Demo county, security hardening, accessibility"),
    ("11", "Workflow builder and county pilot", "Apr – May 2027", "Visual agent builder for each county; county pilot; final evaluation"),
]
t = doc.add_table(rows=1, cols=4)
t.style = "Table Grid"
for c, txt in zip(t.rows[0].cells, ("#", "Iteration", "Dates", "Result")):
    c.text = txt
    c.paragraphs[0].runs[0].bold = True
for r in rows:
    for c, txt in zip(t.add_row().cells, r):
        c.text = txt

# 4
h("4. Tools and technologies")
bullets([
    ("Languages: ", "Python (backend, pipeline, agents), TypeScript (frontend)."),
    ("Backend: ", "FastAPI, SQLAlchemy, Alembic."),
    ("Frontend: ", "Next.js / React, IBM Carbon design system."),
    ("Database: ", "PostgreSQL, with each county's data kept apart in the database itself (row-level security)."),
    ("File storage: ", "S3-compatible object storage (SeaweedFS in development)."),
    ("Background jobs and workflows: ", "Redis with RQ workers; our own workflow runner on PostgreSQL, which waits for reviewers and resumes."),
    ("PDF and OCR: ", "PyMuPDF, Tesseract OCR."),
    ("AI model: ", "Google Gemini; every answer is checked against its source page."),
    ("Agents: ", "LangGraph for each AI agent's reasoning loop."),
    ("Workflow builder: ", "React Flow."),
    ("Infrastructure: ", "Docker Compose, Git/GitHub."),
])

# 5
h("5. Architecture confirmation")
p("architecture_dg_version1.1 is no longer current. The diagram below is the final architecture we are building.")
image("architecture.png", "TRACE-C system architecture (print from architecture.svg).", 6.0)
h("Four layers", 2)
bullets([
    ("Input: ", "county applicant portal. Application form, direct document uploads, intake checks, certify and submit."),
    ("Extraction: ", "a fixed stage on every submission. Rules read what they can; Gemini reads drawing sheets and "
                     "values; rules check every Gemini answer against the page. Results are stored for the agents: "
                     "evidence, structure, a PageIndex-style tree index with summaries, facts, and version changes."),
    ("Agent workflow: ", "each county arranges its own agents and the points where people step in (workflow builder "
                         "and runner). Each agent finds where to look through the tree and facts, re-reads that region "
                         "at high resolution, checks it against the report, calculations and code library, and writes "
                         "a finding with evidence."),
    ("Review: ", "staff confirm, edit or dismiss each finding; a corrections letter is built from confirmed findings; "
                 "the applicant resubmits and the new version is compared with the last; the county issues approval."),
])
p("PostgreSQL, object storage, job queue, security (roles, MFA, activity log, backups), code library, usage and emails.",
  "Foundation: ")
h("Main changes from the earlier design", 2)
bullets([
    "Single local tool → multi-county web platform.",
    "Agents work on stored, traced evidence and a tree index instead of reading PDFs directly.",
    "A person confirms every finding.",
    "Applicant portal and resubmission loop added.",
])

# 6
h("6. Visual assets")
p("Logo: none yet; can be designed. Screenshots of working features:")
image("screen-finding-traced.png", "A finding traced back to its source: the callout is boxed on the drawing sheet, with the reason below.")
image("screen-sheets.png", "Drawing sheets read from the set, with confidence, flags and seal details.")
image("screen-applicant-form.png", "Applicant portal: the county's application form, saved as you type.")
image("screen-applicant-uploads.png", "Applicant portal: document uploads with automatic intake checks.")

out = HERE / "TRACE-C_Poster_Answers.docx"
doc.save(out)
print(out)
