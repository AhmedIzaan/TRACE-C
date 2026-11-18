"""A county's data out (T10.3, J7, M4): counties must not be locked in. CSV of applications, comments and timings; a ZIP per application.

    GET /export/applications.csv   one row per application: record number, permit type, state, applicant, dates, versions, rounds, comments, approval
    GET /export/comments.csv       one row per comment or note: application, round, kind, wording, where from, author, dates, whether it was sent, the applicant's answer
    GET /export/timings.csv        one row per state change: application, from, to, when, who (a person's id is not exported; "system" or "staff"/"applicant")
    GET /projects/{id}/export.zip  everything about one application: its files (every version), comments and notes, answers, activity, decisions, rounds, the corrections reports and the stamped copies

Action `export.read` (county admin and review lead): the exports contain applicants' details and internal notes, which are the county's own records. Every export is logged (`export.created`).
Cells that begin with `=`, `+`, `-` or `@` are prefixed with an apostrophe so a spreadsheet does not run them as formulas. Rows are cut at the county's own data (row-level security).
A ZIP over MAX_ZIP_MB is refused (413) rather than built in memory.
"""
import csv
import io
import json
import re
import zipfile

from fastapi import HTTPException
from fastapi.responses import Response
from sqlalchemy import select, text

from . import activity, storage
from .models import (Activity, Approval, Comment, CommentAnswer, Finding, FindingDecision, Jurisdiction, Project, Round, SubmittedFile, User, Version)

MAX_ZIP_MB = 400
FORMULA = ("=", "+", "-", "@", "\t", "\r")


def safe(value):
    """A cell value for a CSV: text, with a leading formula character neutralised."""
    if value is None:
        return ""
    s = value.isoformat() if hasattr(value, "isoformat") else str(value)
    return "'" + s if s.startswith(FORMULA) else s


def to_csv(header, rows):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(header)
    for row in rows:
        w.writerow([safe(c) for c in row])
    return "﻿" + out.getvalue()          # a byte-order mark so Excel reads the accents


def _names(session):
    return dict(session.execute(select(User.id, User.name)).all())


def applications_rows(session):
    names = _names(session)
    rows = []
    projects = session.scalars(select(Project).where(Project.state != "draft").order_by(Project.created_at)).all()
    versions = {}
    for v in session.scalars(select(Version)).all():
        versions[v.project_id] = versions.get(v.project_id, 0) + 1
    rounds = dict(session.execute(text("select project_id, count(*) from rounds group by project_id")).all())
    comments = dict(session.execute(text("select project_id, count(*) from comments where kind = 'comment' and deleted_at is null and released_at is not null group by project_id")).all())
    approved = {a.project_id: a for a in session.scalars(select(Approval)).all()}
    for p in projects:
        ap = approved.get(p.id)
        rows.append([p.record_number, p.permit_type, p.name, p.state, p.priority, p.applicant_name or names.get(p.owner_user_id, ""), p.address, p.parcel,
                     p.created_at, p.submitted_at, versions.get(p.id, 0), rounds.get(p.id, 0), comments.get(p.id, 0), ap.approved_at if ap else "", names.get(ap.approved_by, "") if ap else ""])
    return ["record_number", "permit_type", "name", "state", "priority", "applicant", "address", "parcel", "created_at", "submitted_at", "versions", "rounds", "comments_sent",
            "approved_at", "approved_by"], rows


def comments_rows(session):
    names = _names(session)
    answers = {a.comment_id: a.body for a in session.scalars(select(CommentAnswer)).all()}
    rec = dict(session.execute(select(Project.id, Project.record_number)).all())
    rows = []
    for c in session.scalars(select(Comment).where(Comment.deleted_at.is_(None)).order_by(Comment.created_at)).all():
        cr = c.code_ref or {}
        rows.append([rec.get(c.project_id, ""), c.round, c.kind, c.body, "finding" if c.finding_agent else "markup" if any(e.get("source") == "markup" for e in c.evidence or []) else "written",
                     c.finding_agent or "", " ".join(x for x in (cr.get("code"), cr.get("edition"), cr.get("section")) if x), names.get(c.author_id, ""), c.created_at,
                     c.released_at or "", "yes" if c.resolved_at else "", "carried" if c.carried_from else "", answers.get(c.id, "")])
    return ["record_number", "round", "kind", "wording", "made_from", "check", "code_section", "author", "created_at", "sent_at", "closed", "carried", "applicant_answer"], rows


def timings_rows(session):
    rec = dict(session.execute(select(Project.id, Project.record_number)).all())
    rows = []
    for a in session.scalars(select(Activity).where(Activity.event.in_(("application.state_changed", "application.submitted", "application.resubmitted", "round.released", "application.approved")))
                             .order_by(Activity.created_at)).all():
        p = a.payload or {}
        rows.append([rec.get(a.project_id, ""), a.event, p.get("from", ""), p.get("to", ""), p.get("round", p.get("version", "")), a.created_at, "system" if a.actor_kind == "system" else "person"])
    return ["record_number", "event", "from", "to", "round_or_version", "at", "by"], rows


def csv_response(name, header, rows):
    return Response(to_csv(header, rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})


def project_zip(session, project):
    """The ZIP of one application as bytes."""
    names = _names(session)
    county = session.get(Jurisdiction, project.jurisdiction_id)
    files = session.scalars(select(SubmittedFile).where(SubmittedFile.project_id == project.id).order_by(SubmittedFile.uploaded_at)).all()
    versions = {v.id: v.number for v in session.scalars(select(Version).where(Version.project_id == project.id)).all()}
    if sum(f.size or 0 for f in files) > MAX_ZIP_MB * 1_000_000:
        raise HTTPException(413, f"The files are over {MAX_ZIP_MB} MB: export them from storage instead.")
    buffer = io.BytesIO()
    used = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            if not f.object_key or f.status == "blocked":
                continue
            base = re.sub(r"[^\w.\- ]", "_", f.name) or "file.pdf"
            name = f"files/v{versions.get(f.version_id, 0)}/{f.slot}/{base}"
            while name in used:
                name = name.replace(base, "_" + base, 1)
            used.add(name)
            try:
                z.writestr(name, storage.get(f.object_key))
            except Exception:
                z.writestr(name + ".missing.txt", "The stored file could not be read.")
        comments = session.scalars(select(Comment).where(Comment.project_id == project.id).order_by(Comment.created_at)).all()
        answers = {a.comment_id: a.body for a in session.scalars(select(CommentAnswer).where(CommentAnswer.project_id == project.id)).all()}
        z.writestr("comments.csv", to_csv(["round", "kind", "wording", "check", "author", "created_at", "sent_at", "withdrawn", "closed", "applicant_answer"],
                                          [[c.round, c.kind, c.body, c.finding_agent or "", names.get(c.author_id, ""), c.created_at, c.released_at or "", "yes" if c.deleted_at else "", "yes" if c.resolved_at else "", answers.get(c.id, "")] for c in comments]))
        z.writestr("activity.csv", to_csv(["at", "event", "who", "details"], [[a.created_at, a.event, names.get(a.actor_user_id, a.actor_kind), json.dumps(a.payload or {}, ensure_ascii=False)]
                                                                               for a in session.scalars(select(Activity).where(Activity.project_id == project.id).order_by(Activity.created_at)).all()]))
        z.writestr("finding_decisions.csv", to_csv(["at", "check", "decision", "reason", "edited_wording", "who"], [[d.created_at, d.agent, d.decision, d.reason or "", d.edited_sentence or "", names.get(d.decided_by, "")]
                                                                                                                 for d in session.scalars(select(FindingDecision).where(FindingDecision.project_id == project.id).order_by(FindingDecision.created_at)).all()]))
        z.writestr("findings.csv", to_csv(["check", "kind", "severity", "discipline", "sentence", "status"], [[f.agent, f.kind, f.severity, f.discipline, f.sentence, f.status] for f in session.scalars(
            select(Finding).where(Finding.project_id == project.id, Finding.version_id == max(versions, key=versions.get)).order_by(Finding.agent, Finding.kind)).all()]) if versions else to_csv(["check"], []))
        z.writestr("application.json", json.dumps({"record_number": project.record_number, "county": county.name, "permit_type": project.permit_type, "name": project.name, "state": project.state,
                                                  "address": project.address, "parcel": project.parcel, "answers": project.answers or {}, "code_editions": project.code_editions,
                                                  "certification": project.certification, "submitted_at": project.submitted_at.isoformat() if project.submitted_at else None},
                                                 ensure_ascii=False, indent=2, default=str))
        for r in session.scalars(select(Round).where(Round.project_id == project.id).order_by(Round.number)).all():
            key = f"reports/{project.id}/round-{r.number}.pdf"
            if storage.exists(key):
                z.writestr(f"corrections_report_round_{r.number}.pdf", storage.get(key))
        ap = session.scalar(select(Approval).where(Approval.project_id == project.id))
        for f in (ap.files if ap else []):
            z.writestr(f"approved/{re.sub(r'[^\w.\- ]', '_', f['name'])}", storage.get(f["key"]))
    return buffer.getvalue()


def register(app, need, get_session):
    from fastapi import Depends

    def logged(who, session, what, rows):
        activity.record(session, who, "export.created", target=("export", what), payload={"what": what, "rows": rows})
        session.commit()

    @app.get("/export/applications.csv")
    def export_applications(who=Depends(need("export.read")), session=Depends(get_session)):
        header, rows = applications_rows(session)
        logged(who, session, "applications", len(rows))
        return csv_response("applications.csv", header, rows)

    @app.get("/export/comments.csv")
    def export_comments(who=Depends(need("export.read")), session=Depends(get_session)):
        header, rows = comments_rows(session)
        logged(who, session, "comments", len(rows))
        return csv_response("comments.csv", header, rows)

    @app.get("/export/timings.csv")
    def export_timings(who=Depends(need("export.read")), session=Depends(get_session)):
        header, rows = timings_rows(session)
        logged(who, session, "timings", len(rows))
        return csv_response("timings.csv", header, rows)

    @app.get("/projects/{project_id}/export.zip")
    def export_project(project_id: str, who=Depends(need("export.read")), session=Depends(get_session)):
        project = session.get(Project, project_id)
        data = project_zip(session, project)
        activity.record(session, who, "export.created", project_id=project.id, target=("project", project.id), payload={"what": "application_zip", "bytes": len(data)})
        session.commit()
        name = f"{project.record_number or project.id}.zip"
        return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "private, no-store"})
