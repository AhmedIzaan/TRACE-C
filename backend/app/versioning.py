"""Making the next version of an application (T7.2): version n+1, open, with copies of version n's files (the same stored objects, so unchanged files cost nothing).
Used by `POST /projects/{id}/versions` (staff) and by the applicant starting their corrections (`app/applications.py`)."""
from fastapi import HTTPException
from sqlalchemy import select

from . import activity, states
from .models import SubmittedFile, Version


def next_version(session, who, project_id):
    """Create version n+1 from the newest one, which must be frozen. Returns (version, number of files copied). Does not commit."""
    from .models import Project
    states.need_open(session.get(Project, project_id))
    last = session.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()
    if last.status == "open":
        raise HTTPException(409, f"Version {last.number} is still open; change its files or extract it first.")
    version = Version(project_id=project_id, number=last.number + 1)
    session.add(version)
    session.flush()
    files = session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == last.id).order_by(SubmittedFile.uploaded_at)).all()
    for f in files:
        session.add(SubmittedFile(project_id=project_id, version_id=version.id, slot=f.slot, note=f.note, name=f.name,
                                  object_key=f.object_key, sha256=f.sha256, size=f.size, pages=f.pages, status=f.status,
                                  checks=f.checks, info=f.info, uploaded_at=f.uploaded_at))
    activity.record(session, who, "version.created", project_id=project_id, version_id=version.id, target=("version", version.id),
                    payload={"number": version.number, "files_copied": len(files)})
    return version, len(files)
