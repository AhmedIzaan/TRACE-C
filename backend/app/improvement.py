"""What we may copy to improve our checks, and only when the county said yes (B6, T10.7). Off by default.

The county's switch is `data_use.improve_checks` in its settings (`app/settingscontent.py`): switching it on records who agreed in writing and when, and every change is a
settings version and an activity event (`settings.saved`). It never covers an AI provider: nothing here sends anything anywhere (G4: provider calls are on a paid tier that does not
train on our data).

`examples(session)` returns the county's staff decisions on findings (confirmed, edited, dismissed) as de-identified examples, `[]` when the switch is off. What an example holds:
the agent, the kind, severity and discipline of the finding, the decision, and the finding's sentence, the reviewer's reason and any edited sentence with identifying text removed. It holds
no project, no person, no id of the county's records. `scrub` removes, from the text, the application's own name, address, parcel, record and permit numbers, the applicant's and engineer's
names, licence number, email addresses and phone numbers; it errs on the side of removing. Staff names are never read (the decision's `decided_by` is not copied).

    GET /data-use/preview     (action `settings.manage`: county admin)   what would be copied now: the switch, the count by decision, and a few examples, so the county sees
                              exactly what the switch means before and after it turns it on. With the switch off it shows the same counts and no examples, with `enabled: false`.
"""
import re

from sqlalchemy import text

from . import county_settings, settingscontent

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")
MARK = "[removed]"
MIN_TERM = 3          # a name shorter than this is not searched for (it would cut ordinary words)


def terms_of(project):
    """The identifying strings of an application, longest first so a long address goes before the street inside it."""
    found = {project.name, project.address, project.parcel, project.record_number, project.engineer_name, project.engineer_license, project.applicant_name, project.applicant_email}
    found.update(project.permit_numbers or [])
    for part in (project.address, project.engineer_name, project.applicant_name):
        found.update((part or "").replace(",", " ").split())      # each word of a name or address: "Cedar", "Court", a surname
    return sorted({t.strip() for t in found if t and len(t.strip()) >= MIN_TERM}, key=len, reverse=True)


def scrub(value, terms):
    if not value:
        return value
    out = EMAIL.sub(MARK, value)
    out = PHONE.sub(MARK, out)
    for term in terms:
        out = re.sub(re.escape(term), MARK, out, flags=re.IGNORECASE)
    return out


def _latest(session):
    return session.execute(text(
        "select distinct on (d.version_id, d.agent, d.fingerprint) d.id, d.project_id, d.version_id, d.fingerprint, d.created_at, d.agent, d.decision, d.reason, d.edited_sentence, d.sentence, f.kind, f.severity, f.discipline "
        "from finding_decisions d left join findings f on f.version_id = d.version_id and f.agent = d.agent and f.fingerprint = d.fingerprint "
        "order by d.version_id, d.agent, d.fingerprint, d.created_at desc, d.id desc")).mappings().all()


def _digest(*parts):
    """A short stable id that cannot be turned back into the record it came from (a salted hash is not needed: the inputs are random ids)."""
    import hashlib
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:20]


def examples(session, limit=None, since=None, keyed=False):
    """The de-identified examples of this county, or `[]` when the county has not switched the reuse on. `since`: only decisions made at or after that time (the date of the agreement:
    the reuse is never retroactive). `keyed`: each example also carries `key` (one per finding, stable) and `ref` (the decision it shows), for the export tool (`app/improvement_export.py`)."""
    from .models import Project
    if not settingscontent.improve_checks_allowed(county_settings.content_now(session)):
        return []
    cache, out = {}, []
    for row in _latest(session):
        if row["decision"] not in ("confirmed", "edited", "dismissed"):
            continue                                                  # a reopened finding is not a decision
        if since is not None and row["created_at"] < since:
            continue
        pid = row["project_id"]
        if pid not in cache:
            project = session.get(Project, pid)
            cache[pid] = terms_of(project) if project else []
        terms = cache[pid]
        out.append({"agent": row["agent"], "kind": row["kind"], "severity": row["severity"], "discipline": row["discipline"], "decision": row["decision"],
                    "sentence": scrub(row["sentence"], terms), "reason": scrub(row["reason"], terms), "edited_sentence": scrub(row["edited_sentence"], terms),
                    **({"key": _digest(row["version_id"], row["agent"], row["fingerprint"]), "ref": _digest(row["id"])} if keyed else {})})
        if limit and len(out) >= limit:
            break
    return out


def preview(session, sample=5):
    enabled = settingscontent.improve_checks_allowed(county_settings.content_now(session))
    rows = [r for r in _latest(session) if r["decision"] in ("confirmed", "edited", "dismissed")]
    counts = {}
    for r in rows:
        counts[r["decision"]] = counts.get(r["decision"], 0) + 1
    return {"enabled": enabled, "decisions": len(rows), "by_decision": counts, "examples": examples(session, sample) if enabled else []}


def register(app, need, get_session):
    from fastapi import Depends

    @app.get("/data-use/preview")
    def data_use_preview(who=Depends(need("settings.manage")), session=Depends(get_session)):
        """What would be copied to improve our checks, and whether the county has allowed it."""
        return preview(session)
