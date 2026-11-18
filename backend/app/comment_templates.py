"""A county's standard comments (T6.7, I2): a library of wordings, linked to code sections, that reviewers pick from and that "make comment" uses.

A template has a title, the wording (up to 2000 characters), and optionally the code and section it is about (`IBC` / `1809.4`). Staff read the library (`template.read`); a county admin or
review lead writes it (`template.manage`). Archiving hides a template from the picker without deleting it. Used in two places (`comments.create`): a reviewer names a `template_id` (the wording
and the code reference come from it), and a comment made from a finding that cites a code section the library has a template for starts from the county's wording instead of the checker's, unless
the reviewer already edited the wording. A comment made from a template says so (`template_id` in its creation event); the wording is copied, so editing the template later changes no comment.

Routes (`register`): GET|POST /comment-templates, PATCH|DELETE /comment-templates/{id} (DELETE archives).
"""
from pydantic import BaseModel, Field
from sqlalchemy import select

from fastapi import HTTPException

from . import activity, codelib
from .models import CommentTemplate, now

MAX_BODY = 2000


class TemplateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=MAX_BODY)
    code: str | None = Field(default=None, max_length=20)
    section: str | None = Field(default=None, max_length=40)


class TemplatePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=MAX_BODY)
    code: str | None = Field(default=None, max_length=20)
    section: str | None = Field(default=None, max_length=40)


def _clean(code, section):
    code, section = (code or "").strip().upper() or None, (section or "").strip() or None
    if section and not code:
        raise HTTPException(422, "A section needs its code (for example IBC).")
    if code and code not in codelib.editions():
        raise HTTPException(422, f"We do not know the code {code}. Known: {', '.join(sorted(codelib.editions()))}.")
    return code, section


def shown(t):
    return {"id": t.id, "title": t.title, "body": t.body, "code": t.code, "section": t.section, "created_at": t.created_at, "updated_at": t.updated_at, "archived": t.archived_at is not None}


def for_section(session, code, section):
    """The newest active template for a code section, or None."""
    if not code or not section:
        return None
    return session.scalars(select(CommentTemplate).where(CommentTemplate.code == code.upper(), CommentTemplate.section == section, CommentTemplate.archived_at.is_(None))
                           .order_by(CommentTemplate.updated_at.desc())).first()


def active(session, template_id):
    t = session.get(CommentTemplate, template_id) if template_id else None
    if t is None or t.archived_at is not None:
        raise HTTPException(404, "Template not found")
    return t


def register(app, need, get_session):
    from fastapi import Depends

    @app.get("/comment-templates")
    def list_templates(q: str | None = None, code: str | None = None, section: str | None = None, archived: bool = False,
                       who=Depends(need("template.read")), session=Depends(get_session)):
        """The library, by title. `q` searches title and wording; `code` and `section` narrow to a code section; `archived` shows the hidden ones."""
        query = select(CommentTemplate).order_by(CommentTemplate.title)
        query = query.where(CommentTemplate.archived_at.is_not(None) if archived else CommentTemplate.archived_at.is_(None))
        if code:
            query = query.where(CommentTemplate.code == code.upper())
        if section:
            query = query.where(CommentTemplate.section == section)
        rows = session.scalars(query).all()
        if q:
            needle = q.lower()
            rows = [t for t in rows if needle in t.title.lower() or needle in t.body.lower()]
        return [shown(t) for t in rows]

    @app.post("/comment-templates", status_code=201)
    def add_template(body: TemplateIn, who=Depends(need("template.manage")), session=Depends(get_session)):
        code, section = _clean(body.code, body.section)
        t = CommentTemplate(title=body.title.strip(), body=body.body.strip(), code=code, section=section, created_by=who.user.id)
        if not t.title or not t.body:
            raise HTTPException(422, "A template needs a title and wording.")
        session.add(t)
        session.flush()
        activity.record(session, who, "template.created", target=("template", t.id), payload={"title": activity.clip(t.title), "code": code, "section": section})
        session.commit()
        return shown(t)

    @app.patch("/comment-templates/{template_id}")
    def change_template(template_id: str, body: TemplatePatch, who=Depends(need("template.manage")), session=Depends(get_session)):
        t = active(session, template_id)
        fields = body.model_dump(exclude_unset=True)
        if "code" in fields or "section" in fields:
            t.code, t.section = _clean(fields.get("code", t.code), fields.get("section", t.section))
        for k in ("title", "body"):
            if fields.get(k) is not None:
                setattr(t, k, fields[k].strip())
        t.updated_at = now()
        activity.record(session, who, "template.updated", target=("template", t.id), payload={"fields": sorted(fields)})
        session.commit()
        return shown(t)

    @app.delete("/comment-templates/{template_id}", status_code=204)
    def archive_template(template_id: str, who=Depends(need("template.manage")), session=Depends(get_session)):
        t = active(session, template_id)
        t.archived_at = now()
        activity.record(session, who, "template.archived", target=("template", t.id), payload={"title": activity.clip(t.title)})
        session.commit()
