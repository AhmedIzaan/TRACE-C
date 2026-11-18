"""`Context`: what an agent sees (docs/AGENTS.md §2). Read-only and bound to one version. Every method returns
plain dicts (all columns, plus the page number as `page` and the file name), never database rows, in a fixed order
(upload order, page, id), so an agent gives the same answer on every run.

Reviewer corrections (T0.11, `corrections.py`) are applied to sheets and facts: the dict holds the corrected values and
`corrected` lists what changed, `{field: {old, new, by, at, id, reason}}`. The database rows are never changed.
`Context(session, version_id, apply_corrections=False)` gives the extraction as it was read."""
from sqlalchemy import select

from . import codelib, corrections, county_settings, slots
from .models import Correction, Document, Fact, Link, Page, Project, Region, Section, Sheet, Statement, SubmittedFile, Version

PAGE_NUMBERS = {"page_id": "page", "to_page_id": "to_page", "last_page_id": "last_page"}


def _plain(row):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name != "tsv"}


class Context:
    llm = None   # the Gemini adapter, for LLM agents; comes with the first of them

    def __init__(self, session, version_id, apply_corrections=True):
        self.session = session
        self._use_corrections = apply_corrections
        self._found = self._docs = None
        self._ids = {}
        self.version_id = version_id
        version = session.get(Version, version_id)
        self.version = {"id": version.id, "number": version.number, "status": version.status}
        self._project_id = version.project_id
        self._project = session.get(Project, version.project_id)
        project = _plain(self._project)
        created = project.pop("created_at")
        # The editions in force on the day the application was created, by the county's settings (T2.7, H4/H7): `{code: {edition,
        # effective_from, effective_to, amendments_note, amendments_url}}`, e.g. `application["adopted_codes"]["CBC"]["edition"]`.
        project["adopted_codes"] = county_settings.adopted_codes_for(session, created)
        # The editions this application is reviewed against (T8.1): fixed at submit from the county's settings, or a reviewer's override (with `source` and `reason`);
        # older applications without them use the editions in force when they were created.
        stored = project.get("code_editions")
        project["code_editions"] = stored if stored is not None else {c: {"edition": i["edition"], "source": "county", "on": created.date().isoformat()} for c, i in project["adopted_codes"].items()}
        self._adopted = {code: info["edition"] for code, info in project["code_editions"].items()}
        self.application = project
        files = session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == version_id)).all()
        self._files = {f.id: (f.uploaded_at.isoformat(), f.id, f.name) for f in files}
        self._pages = {p.id: (p.number, p.file_id) for p in session.scalars(select(Page).where(Page.version_id == version_id))}

    def _place(self, d):
        """(file id, page number) of a row: pages and documents carry their file; the rest, a page."""
        if "page_id" in d:
            number, file_id = self._pages[d["page_id"]]
            return file_id, number
        return d["file_id"], d.get("first_page") or d["number"]

    def _corrections(self):
        """Corrections that count for this version: not withdrawn, made on it or an earlier version, oldest first."""
        if self._found is None:
            self._found = self.session.scalars(
                select(Correction).join(Version, Version.id == Correction.version_id)
                .where(Correction.project_id == self._project_id, Correction.withdrawn_at.is_(None),
                       Version.number <= self.version["number"]).order_by(Correction.created_at, Correction.id)).all() if self._use_corrections else []
        return self._found

    def _correct(self, model, d):
        table = model.__tablename__
        if table not in corrections.ALLOWED:
            return d
        if not self._corrections():
            return {**d, "corrected": {}}
        if self._docs is None:
            self._docs = {x.id: _plain(x) for x in self.session.scalars(select(Document).where(Document.version_id == self.version_id))}
        if table not in self._ids:
            self._ids[table] = set(self.session.scalars(select(model.id).where(model.version_id == self.version_id)))
        d, notes = corrections.apply(table, d, self._docs.get(d.get("document_id")), self._corrections(), self.version_id, self._ids[table])
        return {**d, "corrected": notes}

    def _rows(self, model, *conditions):
        rows = []
        for row in self.session.scalars(select(model).where(model.version_id == self.version_id, *conditions)):
            d = _plain(row)
            d["file_name"] = self._files[self._place(d)[0]][2]
            for column, name in PAGE_NUMBERS.items():
                if d.get(column):
                    d[name] = self._pages[d[column]][0]
            rows.append(self._correct(model, d))
        def order(d):
            file_id, page = self._place(d)
            return (self._files[file_id][:2], page, d["id"])
        return sorted(rows, key=order)

    def pages(self):
        return self._rows(Page)

    def files(self):
        """The version's submitted files (slot, name, sha256, pages, status, intake checks, info), in upload order."""
        rows = [_plain(f) for f in self.session.scalars(select(SubmittedFile).where(SubmittedFile.version_id == self.version_id))]
        for d in rows:
            d["file_name"] = d["name"]
        return sorted(rows, key=lambda d: (d["uploaded_at"].isoformat(), d["id"]))

    def slots(self):
        """The application's document slots with `required` and `reason` for its answers now (`app/slots.py`): the slots of the config
        version it pins, else the default template's. `[{key, label, kind (drawings|report|other), multiple, help, if_missing
        (blocked|warning), required, reason, condition, fields: [{name, label, answer, shown}]}]`, in the config's order."""
        return slots.slots_for(self.session, self._project)

    def documents(self):
        return self._rows(Document)

    def sheets(self):
        return self._rows(Sheet)

    def regions(self, kind=None):
        return self._rows(Region, *([Region.kind == kind] if kind else []))

    def links(self, kind=None):
        return self._rows(Link, *([Link.kind == kind] if kind else []))

    def statements(self, kind=None):
        return self._rows(Statement, *([Statement.kind == kind] if kind else []))

    def sections(self, document_id):
        return sorted(self._rows(Section, Section.document_id == document_id), key=lambda s: s["order"])

    def facts(self, topic=None):
        return self._rows(Fact, *([Fact.topic == topic] if topic else []))

    def previous(self):
        """The context of the previous frozen version of this project, or None."""
        found = self.session.scalars(select(Version).where(
            Version.project_id == self._project_id, Version.status == "frozen", Version.number < self.version["number"])
            .order_by(Version.number.desc())).first()
        return Context(self.session, found.id) if found else None

    def code(self, code, edition=None, section=None):
        """The code library entry `{code, edition, section, title, summary, key_values, related, source_note}`, or None when we hold none
        (T2.6; `code` is IBC, CBC, ASCE7 or IRC; `edition` "2021" or "7-16"; `section` as numbered, e.g. "1613.2.5"). No code text: only our
        summaries and key values. `codelib.parse_edition` / `adopted_asce7` / `entry_for` map a stated edition to the entry.
        Without `edition` (`ctx.code("CBC", section="1613.2.5")`) the edition the county had adopted when the application was created is used
        (`application["adopted_codes"]`, T2.7); None when it adopted none of that code."""
        if section is None:
            raise TypeError("code() needs a section")
        edition = edition or self._adopted.get(code)
        return codelib.get(self.session, code, edition, section) if edition else None

    def code_search(self, code, edition=None, prefix=None):
        """The library's entries of one edition whose section number starts with `prefix` (all of it when None), in section order:
        `ctx.code_search("IBC", "2021", "1613")` is the earthquake loads section and its parts. Without `edition`, the adopted one (see `code`);
        an empty list when there is none."""
        edition = edition or self._adopted.get(code)
        return codelib.search(self.session, code, edition, prefix) if edition else []
