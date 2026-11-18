"""Code editions per application (T8.1, H4, H7): which edition of each code an application is reviewed against.

`fix(session, project, on)` stores, when the application is submitted (or staff create it), the editions the county had adopted on that date (`county_settings.adopted_codes_for`), as
`projects.code_editions` = `{code: {edition, source: "county", on}}`. They stay as they were even if the county adopts a new edition later. A reviewer may set another edition of a code with a
reason (`PUT /projects/{id}/code-editions/{code}`, at least 5 characters; the edition must be one our library knows) and put the county's back (`DELETE`; the override keeps the county's edition it replaced, so this restores exactly that). Agents read the result through the context
(`ctx.application["code_editions"]`, and `ctx.code(...)` without an edition uses it); an application with none stored falls back to the editions in force on the day it was created.
Closed (approved, withdrawn, expired) applications refuse changes. Action: `application.code_edition` (county staff who review); reads: `finding.read`.
"""
from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import activity, codelib, county_settings, states
from .models import Project, now


class EditionIn(BaseModel):
    edition: str = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=500)


def county_editions(session, on):
    """`{code: {edition, source: "county", on}}` for the date `on`."""
    day = (on.date() if hasattr(on, "date") else on).isoformat()
    return {code: {"edition": info["edition"], "source": "county", "on": day} for code, info in county_settings.adopted_codes_for(session, on).items()}


def fix(session, project, on):
    """Store the county's adopted editions for `on` on the application, once (an application keeps the ones it was first given)."""
    if project.code_editions is None:
        project.code_editions = county_editions(session, on)
    return project.code_editions


def effective(session, project):
    """The editions in force for the application: what is stored, else the county's on the day it was created."""
    return project.code_editions if project.code_editions is not None else county_editions(session, project.created_at)


def _known(code, edition):
    return code in codelib.editions() and edition in codelib.editions()[code]["editions"]


def set_override(session, who, project, code, edition, reason):
    states.need_open(project)
    reason = reason.strip()
    if len(reason) < 5:
        raise HTTPException(422, "Say why this edition applies (a few words).")
    if code not in codelib.editions():
        raise HTTPException(422, f"We do not know the code {code}.")
    if not _known(code, edition):
        raise HTTPException(422, f"We hold no {code} {edition}. Known editions: " + ", ".join(sorted(codelib.editions()[code]["editions"])) + ".")
    current = dict(effective(session, project))
    was = (current.get(code) or {}).get("edition")
    if was == edition and (current.get(code) or {}).get("source") == "override":
        raise HTTPException(409, "That is already the edition.")
    before = current.get(code) or {}
    county = before if before.get("source") != "override" else before.get("county")      # what the county had given it, kept so that putting it back restores exactly that
    current[code] = {"edition": edition, "source": "override", "on": before.get("on") or now().date().isoformat(), "reason": reason[:500], "by": who.user.id, "at": now().isoformat(),
                     **({"county": {"edition": county["edition"], "on": county.get("on")}} if county else {})}
    project.code_editions = current
    activity.record(session, who, "application.code_edition_set", project_id=project.id, target=("project", project.id),
                    payload={"code": code, "edition": edition, "from": was, "reason": activity.clip(reason, 200)})


def clear_override(session, who, project, code):
    states.need_open(project)
    current = dict(effective(session, project))
    if (current.get(code) or {}).get("source") != "override":
        raise HTTPException(409, "There is no override to remove.")
    county = current[code].get("county")
    if county:
        current[code] = {"edition": county["edition"], "source": "county", "on": county.get("on")}
    else:
        current.pop(code)
    project.code_editions = current
    activity.record(session, who, "application.code_edition_reset", project_id=project.id, target=("project", project.id), payload={"code": code})


def register(app, need, get_session):
    from fastapi import Depends

    @app.get("/projects/{project_id}/code-editions")
    def read_editions(project_id: str, who=Depends(need("finding.read")), session=Depends(get_session)):
        """The editions this application is reviewed against, with where each came from."""
        project = session.get(Project, project_id)
        return {"stored": project.code_editions is not None, "editions": effective(session, project)}

    @app.put("/projects/{project_id}/code-editions/{code}")
    def put_edition(project_id: str, code: str, body: EditionIn, who=Depends(need("application.code_edition")), session=Depends(get_session)):
        project = session.get(Project, project_id)
        set_override(session, who, project, code.upper(), body.edition.strip(), body.reason)
        session.commit()
        return {"stored": True, "editions": project.code_editions}

    @app.delete("/projects/{project_id}/code-editions/{code}")
    def delete_edition(project_id: str, code: str, who=Depends(need("application.code_edition")), session=Depends(get_session)):
        project = session.get(Project, project_id)
        clear_override(session, who, project, code.upper())
        session.commit()
        return {"stored": True, "editions": project.code_editions}
