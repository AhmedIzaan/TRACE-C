"""Platform tables: projects (the application form), versions (a file set), submitted files (one per slot upload
in a version), jobs, and the extraction map, starting with pages and text blocks (step 1). Every file, job and
extraction row belongs to a version; extraction rows of other versions are never touched.

Boxes are in the display frame (the page as a person sees it, rotation applied), in PDF points.
"""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Computed, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, false
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, jurisdiction_default


def new_id():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc)


class Jurisdiction(Base):
    """A building authority (county or city). Global: not row-level secured; the app role can read it, not write it."""
    __tablename__ = "jurisdictions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(60), unique=True)       # used in URLs and the X-Jurisdiction header
    state: Mapped[str | None] = mapped_column(String(2))
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    adopted_codes: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Tenant:
    """Mixin for every table that belongs to one jurisdiction. Postgres row-level security (migration d4e1a7c93b58)
    shows the app role only rows whose `jurisdiction_id` is the transaction's `app.jurisdiction`. The value comes from
    the request or job (`db.current_jurisdiction`), never from a client body."""
    jurisdiction_id: Mapped[str] = mapped_column(String(36), ForeignKey("jurisdictions.id"), index=True, default=jurisdiction_default)


class Project(Tenant, Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(300))
    jurisdiction: Mapped[str] = mapped_column(String(200))   # authority name as shown (free text); the tenant is jurisdiction_id
    address: Mapped[str | None] = mapped_column(String(300))
    parcel: Mapped[str | None] = mapped_column(String(100))
    permit_type: Mapped[str | None] = mapped_column(String(100))
    permit_numbers: Mapped[list] = mapped_column(JSONB, default=list)
    scope: Mapped[str | None] = mapped_column(Text)
    occupancy: Mapped[str | None] = mapped_column(String(50))
    risk_category: Mapped[str | None] = mapped_column(String(10))
    code_edition: Mapped[str | None] = mapped_column(String(100))
    engineer_name: Mapped[str | None] = mapped_column(String(200))
    engineer_license: Mapped[str | None] = mapped_column(String(50))
    submission_type: Mapped[str] = mapped_column(String(20), default="initial")   # initial | resubmittal
    cycle: Mapped[int] = mapped_column(Integer, default=1)
    new_foundations: Mapped[bool] = mapped_column(Boolean, default=True)
    structural_work: Mapped[bool] = mapped_column(Boolean, default=True)
    warnings_accepted: Mapped[bool] = mapped_column(Boolean, default=False)
    # The applicant who owns the application (the portal comes in step 3); null for projects staff created.
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # Who an application staff created is for, while the applicant has no account (T3.8, A9): claimed when they log in with that email.
    applicant_name: Mapped[str | None] = mapped_column(String(200))
    applicant_email: Mapped[str | None] = mapped_column(String(254))
    # The permit type and the published config version this application started with (T2.1, F8): it keeps that version for good.
    # Null for applications made before configuration existed, and for a free-text `permit_type` that names no permit type.
    permit_type_id: Mapped[str | None] = mapped_column(ForeignKey("permit_types.id"), index=True)
    config_version_id: Mapped[str | None] = mapped_column(ForeignKey("config_versions.id"), index=True)
    # The answers to the pinned version's form (T2.3). Null: the form columns above are the answers (`app/slots.py`).
    answers: Mapped[dict | None] = mapped_column(JSONB)
    # The county's own number for the application (T2.7, D8), e.g. BLD-2026-00007: given when a permit type is pinned, by the county's numbering
    # format; unique in the county. Null for applications without a pinned permit type.
    record_number: Mapped[str | None] = mapped_column(String(40))
    # Where the application is (ARCHITECTURE §5; `app.states`): `draft` (the applicant is filling it in: county staff and agents do not
    # see it), then submitted, processing, intake… Applications made by staff start `in_review`.
    state: Mapped[str] = mapped_column(String(20), default="in_review", index=True)
    code_editions: Mapped[dict | None] = mapped_column(JSONB)         # {code: {edition, source: county|override, on, reason?}} fixed at submit (T8.1); null on older applications
    priority: Mapped[str] = mapped_column(String(10), default="normal")    # normal | expedited (T5.5, I14): a flag that sorts the staff queue
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    certification: Mapped[dict | None] = mapped_column(JSONB)        # D10: {statement, name, user_id, email, at, ip}
    draft_step: Mapped[int | None] = mapped_column(Integer)          # the wizard step a draft was left on
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    files: Mapped[list["SubmittedFile"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="SubmittedFile.uploaded_at")
    jobs: Mapped[list["Job"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Job.created_at")
    __table_args__ = (Index("ix_projects_record_number", "jurisdiction_id", "record_number", unique=True, postgresql_where="record_number IS NOT NULL"),)


class Version(Tenant, Base):
    """A file set of a project: v1, v2... `open` while its files can change; `frozen` once extraction has started."""
    __tablename__ = "versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="open")   # open | frozen
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_versions_project_number", "project_id", "number", unique=True),)


class SubmittedFile(Tenant, Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    slot: Mapped[str] = mapped_column(String(40))
    note: Mapped[str | None] = mapped_column(String(300))
    name: Mapped[str] = mapped_column(String(300))
    object_key: Mapped[str | None] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(BigInteger)
    pages: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="checking")   # checking | ok | warnings | blocked
    checks: Mapped[list] = mapped_column(JSONB, default=list)
    info: Mapped[dict] = mapped_column(JSONB, default=dict)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    project: Mapped[Project] = relationship(back_populates="files")


class Job(Tenant, Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))            # intake | extraction
    status: Mapped[str] = mapped_column(String(20), default="queued")   # queued | running | done | failed
    step: Mapped[str | None] = mapped_column(String(100))
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)   # per step: counts, seconds, notes
    steps: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")   # steps asked for; [] = all
    gemini_calls: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="jobs")


class LlmCall(Tenant, Base):
    """One Gemini ask: answered from the cache (cache_hit) or one API request (ok, or failed with `error`).
    Cost is not stored; compute it later from the tokens and the model."""
    __tablename__ = "llm_calls"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    step: Mapped[str] = mapped_column(String(30))            # extraction step key (sheets, facts), later also agent ids
    label: Mapped[str] = mapped_column(String(200), default="")
    model: Mapped[str] = mapped_column(String(100))
    cache_hit: Mapped[bool] = mapped_column(Boolean)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)          # the key is replaced by [key] before it gets here
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Page(Tenant, Base):
    """One page of one submitted file, as ingested (step 1)."""
    __tablename__ = "pages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    number: Mapped[int] = mapped_column(Integer)                 # 1-based within the file
    width: Mapped[float] = mapped_column(Float)                  # display frame, points
    height: Mapped[float] = mapped_column(Float)
    rotation: Mapped[int] = mapped_column(Integer, default=0)
    pdf_words: Mapped[int] = mapped_column(Integer, default=0)   # words in the PDF text layer
    ocr: Mapped[str] = mapped_column(String(10), default="none") # full (every page) | skipped (no OCR engine)
    ocr_words: Mapped[int] = mapped_column(Integer, default=0)
    image_cover: Mapped[float] = mapped_column(Float, default=0.0)  # share of the page under large images
    preview_key: Mapped[str | None] = mapped_column(String(300))
    preview_width: Mapped[int | None] = mapped_column(Integer)
    preview_height: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")          # all block text, reading order
    notes: Mapped[list] = mapped_column(JSONB, default=list)     # what could not be read and why
    unread: Mapped[list] = mapped_column(JSONB, default=list)    # areas OCR saw text but could not read: [{box, conf}]
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    __table_args__ = (Index("ix_pages_tsv", "tsv", postgresql_using="gin"),
                      Index("ix_pages_file_number", "file_id", "number", unique=True))


class Block(Tenant, Base):
    """A block of text on a page: PDF text block, annotation, or OCR block. Lines keep their own boxes."""
    __tablename__ = "blocks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)                 # order on the page
    source: Mapped[str] = mapped_column(String(12))              # pdf | annotation | ocr
    text: Mapped[str] = mapped_column(Text)
    x0: Mapped[float] = mapped_column(Float)
    y0: Mapped[float] = mapped_column(Float)
    x1: Mapped[float] = mapped_column(Float)
    y1: Mapped[float] = mapped_column(Float)
    size: Mapped[float | None] = mapped_column(Float)            # font size of the first line
    lines: Mapped[list] = mapped_column(JSONB, default=list)     # [{text, box, size, dir, font, bold, conf}]
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    __table_args__ = (Index("ix_blocks_tsv", "tsv", postgresql_using="gin"),)


def _box():
    return mapped_column(JSONB, nullable=True)   # [x0, y0, x1, y1], display frame points


class Document(Tenant, Base):
    """A run of pages in one file that forms one document (step 2): drawing set, report, addendum,
    appendix, letter."""
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))          # kinds in pipeline/data/doctypes.yaml
    first_page: Mapped[int] = mapped_column(Integer)
    last_page: Mapped[int] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text)
    firm: Mapped[str | None] = mapped_column(String(300))
    date: Mapped[str | None] = mapped_column(String(30))   # ISO date when parsed
    number: Mapped[str | None] = mapped_column(String(100))  # the author's project or job number
    info: Mapped[dict] = mapped_column(JSONB, default=dict)  # cues and confidence
    flags: Mapped[list] = mapped_column(JSONB, default=list)  # things a reviewer should check


class Sheet(Tenant, Base):
    """A drawing sheet (step 3)."""
    __tablename__ = "sheets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), unique=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    number: Mapped[str | None] = mapped_column(String(40), index=True)
    title: Mapped[str | None] = mapped_column(Text)
    discipline: Mapped[str | None] = mapped_column(String(40))
    revision: Mapped[str | None] = mapped_column(String(100))
    date: Mapped[str | None] = mapped_column(String(30))
    number_box: Mapped[list | None] = _box()
    title_box: Mapped[list | None] = _box()
    sources: Mapped[dict] = mapped_column(JSONB, default=dict)   # what title block, index, bookmark each say
    confidence: Mapped[str] = mapped_column(String(10), default="low")   # high | medium | low
    flags: Mapped[list] = mapped_column(JSONB, default=list)


class Region(Tenant, Base):
    """A marked area of a page: title block, seal, notes, sheet index; later views and schedules."""
    __tablename__ = "regions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    box: Mapped[list | None] = _box()
    label: Mapped[str | None] = mapped_column(Text)
    info: Mapped[dict] = mapped_column(JSONB, default=dict)
    step: Mapped[str] = mapped_column(String(20))        # extraction step that made it


class Section(Tenant, Base):
    """A numbered or titled section of a report (step 4)."""
    __tablename__ = "sections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"))
    order: Mapped[int] = mapped_column(Integer)
    level: Mapped[int] = mapped_column(Integer)
    number: Mapped[str | None] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(Text)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"))        # heading page
    last_page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"))
    box: Mapped[list | None] = _box()
    text: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(20))      # bookmark | heading


class DocTable(Tenant, Base):
    """A table read into rows and cells (step 4 report tables; step 5 drawing schedules)."""
    __tablename__ = "tables"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    section_id: Mapped[str | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"))
    box: Mapped[list | None] = _box()
    title: Mapped[str | None] = mapped_column(Text)
    rows: Mapped[list] = mapped_column(JSONB, default=list)   # [[{text, box}]]
    pages: Mapped[list] = mapped_column(JSONB, default=list)  # page ids when it runs over a page break
    step: Mapped[str] = mapped_column(String(20))


class Statement(Tenant, Base):
    """One note or recommendation as written, with its place and topics (steps 3 and 4)."""
    __tablename__ = "statements"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    section_id: Mapped[str | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))        # note | recommendation
    heading: Mapped[str | None] = mapped_column(Text)    # notes heading or section title
    number: Mapped[str | None] = mapped_column(String(20))   # note number as printed
    text: Mapped[str] = mapped_column(Text)
    box: Mapped[list | None] = _box()
    topics: Mapped[list] = mapped_column(JSONB, default=list)
    info: Mapped[dict] = mapped_column(JSONB, default=dict)   # how it was read: {"inferred": true} when labels came from layout
    step: Mapped[str] = mapped_column(String(20))
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    __table_args__ = (Index("ix_statements_tsv", "tsv", postgresql_using="gin"),)


class Link(Tenant, Base):
    """A pointer from one place to another: a drawing reference (see 5/S-201) or a report citation."""
    __tablename__ = "links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))        # reference | cites
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    box: Mapped[list | None] = _box()
    text: Mapped[str] = mapped_column(Text)              # as printed
    target: Mapped[dict] = mapped_column(JSONB, default=dict)   # parsed: {detail, sheet} or {firm, date, title}
    to_page_id: Mapped[str | None] = mapped_column(ForeignKey("pages.id", ondelete="SET NULL"))
    to_document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    info: Mapped[dict] = mapped_column(JSONB, default=dict)   # e.g. how the reference was drawn (text, bubble)
    step: Mapped[str] = mapped_column(String(20))


class Fact(Tenant, Base):
    """A typed design value as stated in a drawing note, drawing table or report page (step 5)."""
    __tablename__ = "facts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(40), index=True)    # pipeline/data/fact_topics.yaml
    value_text: Mapped[str] = mapped_column(Text)                 # as printed
    value_num: Mapped[float | None] = mapped_column(Float)        # in unit, when a number
    unit: Mapped[str | None] = mapped_column(String(20))          # the topic's unit (psf, in, g, text...)
    condition: Mapped[str | None] = mapped_column(Text)           # what it applies to, as stated
    quote: Mapped[str] = mapped_column(Text)                      # the exact text that states it
    box: Mapped[list | None] = _box()
    source: Mapped[str] = mapped_column(String(12))               # note | table | page
    ok: Mapped[bool] = mapped_column(Boolean, default=False)      # passed every check
    info: Mapped[dict] = mapped_column(JSONB, default=dict)       # printed value/unit/per, checks, statement or region id
    step: Mapped[str] = mapped_column(String(20))


class Finding(Tenant, Base):
    """What an agent found in one version, in the docs/AGENTS.md §3 format. The fingerprint is stable across runs
    and versions; one (version, agent, fingerprint) is one row. People change `status`, never agents."""
    __tablename__ = "findings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(60))
    agent_version: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(60))            # e.g. ref.sheet_missing
    severity: Mapped[str] = mapped_column(String(10))        # issue | possible | info
    discipline: Mapped[str] = mapped_column(String(30))
    sentence: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSONB, default=list)   # [{document_id, page_id, box, quote, source, role}]
    code_ref: Mapped[dict | None] = mapped_column(JSONB)
    fingerprint: Mapped[str] = mapped_column(String(40), index=True)
    group_key: Mapped[str | None] = mapped_column(Text)      # same cause = shown as one group
    step_run_id: Mapped[str | None] = mapped_column(ForeignKey("step_runs.id", ondelete="SET NULL"), index=True)   # the workflow step that made it (T5.1)
    status: Mapped[str] = mapped_column(String(12), default="suggested")   # suggested | confirmed | edited | dismissed
    info: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_findings_version_agent_fingerprint", "version_id", "agent", "fingerprint", unique=True),)


class WorkflowRun(Tenant, Base):
    """One run of a workflow template on one version of an application (T5.1, F6, F8, F9). `graph` is a snapshot of the template when the
    run started: the application keeps the workflow it began with. One `running` run per version (a partial unique index)."""
    __tablename__ = "workflow_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    template_key: Mapped[str] = mapped_column(String(60))
    graph: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), default="running")      # running | done | failed | cancelled
    started_by: Mapped[str | None] = mapped_column(String(36))              # null: the system (a run started by accepting at intake counts as the accepter's)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    steps: Mapped[list["StepRun"]] = relationship(cascade="all, delete-orphan", order_by="StepRun.created_at, StepRun.node_id")


class StepRun(Tenant, Base):
    """A queued check, a human review task, or a condition evaluated at run start."""
    __tablename__ = "step_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("workflow_runs.id", ondelete="CASCADE"), index=True)
    node_id: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(10))                           # agent | human | condition
    agent: Mapped[str | None] = mapped_column(String(60))
    title: Mapped[str | None] = mapped_column(String(200))
    queue: Mapped[str | None] = mapped_column(String(60))                   # a human step's discipline queue (T5.2)
    assignee_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)    # who has this task (T5.2)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_on: Mapped[date | None] = mapped_column(Date)                        # when a person's step is due (T5.4, I9); null: the county set no due days
    overdue_noted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # when the scheduler logged task.overdue
    status: Mapped[str] = mapped_column(String(10), default="pending")      # pending | queued | running | waiting | done | failed | skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommentAnswer(Tenant, Base):
    """What the applicant wrote back to one released comment (T7.2, I6): optional, one per comment, editable until they resubmit."""
    __tablename__ = "comment_answers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"), unique=True)
    body: Mapped[str] = mapped_column(Text)
    author_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CommentTemplate(Tenant, Base):
    """A county's standard comment (T6.7, I2): a wording, optionally about a code section. Archived, not deleted."""
    __tablename__ = "comment_templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(String(20))
    section: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Approval(Tenant, Base):
    """An approved application (T7.5, I8, P10): who approved it, when, the stamp, and the stamped copies of the approved version's drawing sets (the originals are never changed)."""
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"))
    approved_by: Mapped[str] = mapped_column(String(36))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    stamp: Mapped[dict] = mapped_column(JSONB)                     # {lines, date}
    files: Mapped[list] = mapped_column(JSONB, default=list)       # [{n, name, slot, key, sha256, pages, size, original_sha256}]


class Round(Tenant, Base):
    """A released review round (T6.5): which version it reviewed, who released it, when, and how many comments went to the applicant. Once per round."""
    __tablename__ = "rounds"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)
    released_by: Mapped[str] = mapped_column(String(36))
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    comment_count: Mapped[int] = mapped_column(Integer)
    __table_args__ = (Index("uq_rounds_project_number", "project_id", "number", unique=True),)


class Comment(Tenant, Base):
    """A comment (for the applicant, sent when the round is released) or an internal note (staff only, never sent) on an application (T6.3, I1, I11, I13).
    From a finding it carries the finding's agent, fingerprint, code reference and evidence. `row_version` is the version check for edits; `released_at` is set when
    the lead releases the round (T6.5); `deleted_at` withdraws it (before release only). Every wording is kept in `comment_revisions` (`app/comments.py`)."""
    __tablename__ = "comments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10))                            # comment | note
    body: Mapped[str] = mapped_column(Text)
    finding_agent: Mapped[str | None] = mapped_column(String(60))
    finding_fingerprint: Mapped[str | None] = mapped_column(String(40))
    code_ref: Mapped[dict | None] = mapped_column(JSONB)
    evidence: Mapped[list] = mapped_column(JSONB, default=list)
    author_id: Mapped[str] = mapped_column(String(36))
    row_version: Mapped[int] = mapped_column(Integer, default=1)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    carried_from: Mapped[str | None] = mapped_column(String(36))            # the previous round's comment this was copied from (T7.4)
    may_be_resolved: Mapped[bool] = mapped_column(Boolean, default=False)   # carried, and the checks no longer find the finding behind it
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))   # a reviewer closed it: not sent
    resolved_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CommentRevision(Tenant, Base):
    """One wording of a comment, with who and when (append-only; the first is the creation)."""
    __tablename__ = "comment_revisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    comment_id: Mapped[str] = mapped_column(String(36))
    row_version: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(Text)
    edited_by: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class FindingDecision(Tenant, Base):
    """A person's decision on a finding (T6.2, F2, I10): confirmed, edited, dismissed or reopened, with who, when and why. Append-only (the app role has INSERT and
    SELECT; a trigger refuses the rest). The finding is named by agent and fingerprint, with no foreign keys, so a decision outlives a finding the agent rewrites.
    The newest row for a finding is its current decision (`app/decisions.py`)."""
    __tablename__ = "finding_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(36))
    version_id: Mapped[str] = mapped_column(String(36))
    agent: Mapped[str] = mapped_column(String(60))
    fingerprint: Mapped[str] = mapped_column(String(40))
    decision: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str | None] = mapped_column(Text)
    edited_sentence: Mapped[str | None] = mapped_column(Text)
    sentence: Mapped[str] = mapped_column(Text)                  # the agent's sentence when the decision was made
    decided_by: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class QueueMember(Tenant, Base):
    """A member of a discipline queue (T5.2, F4). A queue with no members is open to all county staff."""
    __tablename__ = "queue_members"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    queue: Mapped[str] = mapped_column(String(60))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("uq_queue_members", "jurisdiction_id", "queue", "user_id", unique=True),)


class Correction(Tenant, Base):
    """A reviewer's fix to one extracted value. The extraction row is never changed; `Context` applies the correction
    when it hands the row to an agent. `row_id` is the row it was made on (in `version_id`); `match_key` finds the same
    thing in later versions (backend/app/corrections.py). Never edited: withdraw it (`withdrawn_at`) and add a new one."""
    __tablename__ = "corrections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    target: Mapped[str] = mapped_column(String(30))           # table: sheets | facts
    row_id: Mapped[str] = mapped_column(String(36))
    match_key: Mapped[dict] = mapped_column(JSONB)
    field: Mapped[str] = mapped_column(String(60))            # a column, or seals.name / seals.expiry / seals.license_number
    old_value = mapped_column(JSONB)                          # the extracted value when the correction was made
    new_value = mapped_column(JSONB)
    who: Mapped[str] = mapped_column(String(200))             # free text until accounts exist
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Outbox(Base):
    """Side effects waiting to be sent (T1.5). A platform table: no row-level security, `jurisdiction_id` is nullable and
    for reporting only. Written in the caller's transaction (`app.outbox.add`), sent by the `send_outbox` job."""
    __tablename__ = "outbox"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)    # also the idempotency key of the send
    jurisdiction_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("jurisdictions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))                       # email (later sse, webhook)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | sending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))     # when a worker took it (stale `sending` rows are recovered)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_outbox_due", "status", "next_attempt_at"),)


class User(Base):
    """An account (T1.2). A platform table: no row-level security, no jurisdiction (what a user may do in a county comes
    from memberships, T1.3). `email` is stored lower-case; `password_hash` is argon2id."""
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Platform root (T1.4, P6). Set only by `scripts/make_root.py` as the database owner: the app role has no INSERT or UPDATE
    # privilege on this column, so no API can set it. No Python-side default for the same reason (the INSERT must not name it).
    is_platform_root: Mapped[bool] = mapped_column(Boolean, server_default=false())
    __table_args__ = (CheckConstraint("email = lower(email)", name="ck_users_email_lower"),)


class AuthSession(Base):
    """A login session (table `sessions`; platform table). `id` is the sha256 of the random cookie token, so a copy of the
    table cannot be used to log in. Idle timeout 12 h (from last_seen_at), absolute `expires_at` 7 days."""
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    # When this session passed the second factor (T1.8); null until then. Only platform roots are asked for one.
    mfa_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthToken(Base):
    """A single-use emailed token (platform table): `reset` (1 h) or `verify` (48 h). Only the sha256 is stored."""
    __tablename__ = "auth_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(10))          # reset | verify
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (CheckConstraint("purpose in ('reset', 'verify')", name="ck_auth_tokens_purpose"),)


class Membership(Tenant, Base):
    """What a user is in one jurisdiction (T1.3): `county_admin`, `review_lead`, `reviewer` or `outside_reviewer`. Row-level
    secured like the other county tables. An outside reviewer's `limits` name the applications (project ids) and the
    disciplines of findings they may see: `{"applications": [...], "disciplines": [...]}`; for every other role it is `{}`.
    One active (not ended) membership per user and jurisdiction. An outside reviewer may also have an `expires_at`: after it the
    membership gives no access (it stays "not ended" until an admin ends it or a new invitation is accepted). What each role may
    do is `app/authz.py`."""
    __tablename__ = "memberships"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    limits: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))     # outside reviewers only: access stops then (A11)
    __table_args__ = (
        CheckConstraint("role in ('county_admin', 'review_lead', 'reviewer', 'outside_reviewer')", name="ck_memberships_role"),
        CheckConstraint("role = 'outside_reviewer' OR limits = '{}'::jsonb", name="ck_memberships_limits"),
        CheckConstraint("role = 'outside_reviewer' OR expires_at IS NULL", name="ck_memberships_expires"),
        Index("ix_memberships_active", "user_id", "jurisdiction_id", unique=True, postgresql_where="ended_at IS NULL"),
    )


class Invitation(Tenant, Base):
    """A staff invitation (T1.6, C8): a county admin invites an email to a role. A county table (row-level secured). `token_hash`
    is the sha256 of the emailed token (single use); `valid_until` is 7 days after sending. Pending = not accepted, not revoked
    (past `valid_until` it is "expired" but stays listed so it can be resent). One pending invitation per email and county: a new
    one replaces the old (`revoked_at`). `limits` and `expires_at` are those of the membership it will create."""
    __tablename__ = "invitations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(20))
    limits: Mapped[dict] = mapped_column(JSONB, default=dict)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="ck_invitations_email_lower"),
        CheckConstraint("role in ('county_admin', 'review_lead', 'reviewer', 'outside_reviewer')", name="ck_invitations_role"),
        CheckConstraint("role = 'outside_reviewer' OR limits = '{}'::jsonb", name="ck_invitations_limits"),
        CheckConstraint("role = 'outside_reviewer' OR expires_at IS NULL", name="ck_invitations_expires"),
        Index("ix_invitations_pending", "jurisdiction_id", "email", unique=True, postgresql_where="accepted_at IS NULL AND revoked_at IS NULL"),
    )


class Activity(Tenant, Base):
    """The activity log (T1.7, J3): one append-only table, one row per state change, written in the same transaction as the
    change (`app/activity.py: record`). The database refuses UPDATE and DELETE (the app role has only INSERT and SELECT,
    and a trigger refuses the rest), so history cannot be edited. `project_id`, `version_id` and `actor_user_id` are plain
    ids without foreign keys: the log outlives the rows it names. `payload` is small and never holds secrets or file contents."""
    __tablename__ = "activity"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str | None] = mapped_column(String(36))
    version_id: Mapped[str | None] = mapped_column(String(36))
    actor_user_id: Mapped[str | None] = mapped_column(String(36))       # null for the system (worker, scheduler)
    actor_kind: Mapped[str] = mapped_column(String(10))                 # user | system | support | platform
    event: Mapped[str] = mapped_column(String(60))                      # dotted name: project.created, file.uploaded...
    target_type: Mapped[str | None] = mapped_column(String(30))         # project | version | file | correction | job
    target_id: Mapped[str | None] = mapped_column(String(36))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        CheckConstraint("actor_kind in ('user', 'system', 'support', 'platform')", name="ck_activity_actor_kind"),
        CheckConstraint("actor_kind = 'system' OR actor_user_id IS NOT NULL", name="ck_activity_actor"),
        Index("ix_activity_project_created", "jurisdiction_id", "project_id", "created_at"),
    )


class PermitType(Tenant, Base):
    """A kind of permit a county accepts (T2.1), e.g. commercial building or house. `key` (snake_case) is unique in the county and
    is what an application names in `permit_type`; `current_version_id` is the newest published `config_versions` row (null until the
    first publish). Never deleted: `active` false stops new applications."""
    __tablename__ = "permit_types"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    current_version_id: Mapped[str | None] = mapped_column(ForeignKey("config_versions.id", use_alter=True, name="fk_permit_types_current_version"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_permit_types_key", "jurisdiction_id", "key", unique=True),)


class WorkflowTest(Tenant, Base):
    """A test run of a permit type's working-copy workflow on one application (T11.5, F12). Side-effect free: it never writes findings,
    workflow runs, step runs, tasks or emails for the application; the outcome of each step is kept in `result`. `graph` is the graph
    tested. One `running` test per permit type (a partial unique index); the last few per permit type are kept."""
    __tablename__ = "workflow_tests"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    permit_type_id: Mapped[str] = mapped_column(ForeignKey("permit_types.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"))
    graph: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default="running")      # running | done | failed
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConfigVersion(Tenant, Base):
    """One version of a permit type's configuration (T2.1): `draft` (editable, one per permit type) or `published` (immutable: a
    trigger refuses any change to its content, hash, number or state, and its deletion; only `used_at` may be set, once, when an
    application first pins it). `content` is `{form: {schema, ui}, slots: [...], settings}` (backend/app/configcontent.py;
    `config/schemas/permit_type.schema.json`), `content_sha256` the hash of its canonical JSON. A draft already has the number it will
    get when published."""
    __tablename__ = "config_versions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    permit_type_id: Mapped[str] = mapped_column(ForeignKey("permit_types.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(10), default="draft")
    content: Mapped[dict] = mapped_column(JSONB)
    content_sha256: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("state in ('draft', 'published')", name="ck_config_versions_state"),
        CheckConstraint("state = 'draft' OR published_at IS NOT NULL", name="ck_config_versions_published"),
        CheckConstraint("number >= 1", name="ck_config_versions_number"),
        Index("ix_config_versions_number", "permit_type_id", "number", unique=True),
        Index("ix_config_versions_one_draft", "permit_type_id", unique=True, postgresql_where="state = 'draft'"),
    )


class JurisdictionSettings(Tenant, Base):
    """One saved version of a county's settings (T2.7): branding, adopted codes, numbering, due days, email wording
    (`app/settingscontent.py`, `config/schemas/jurisdiction_settings.schema.json`). Every save is a new row; the current settings are the row with
    the highest `number`. Rows never change: the app role has INSERT and SELECT only and a trigger refuses UPDATE and DELETE (the owner may DELETE
    only inside a transaction that sets `app.purge_settings`, for test clean-up). `jurisdictions.settings` stays unused: the app role cannot write it.
    `created_by` is a plain user id (no foreign key, so the history outlives the user); `actor_kind` is `user` or `platform` (the root)."""
    __tablename__ = "jurisdiction_settings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    number: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSONB)
    content_sha256: Mapped[str] = mapped_column(String(64))
    changed: Mapped[list] = mapped_column(JSONB, default=list)           # the parts that differ from the previous version
    created_by: Mapped[str | None] = mapped_column(String(36))
    actor_kind: Mapped[str] = mapped_column(String(10), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        CheckConstraint("actor_kind in ('user', 'platform')", name="ck_jurisdiction_settings_actor_kind"),
        CheckConstraint("number >= 1", name="ck_jurisdiction_settings_number"),
        Index("ix_jurisdiction_settings_number", "jurisdiction_id", "number", unique=True),
    )


class RecordCounter(Tenant, Base):
    """The sequence behind record numbers (T2.7, D8): one row per `stem` (the number with its sequence left out, e.g. `BLD-2026-#`) and county.
    `last_value` is raised by `INSERT ... ON CONFLICT DO UPDATE` inside the transaction that creates the application, so the row lock serializes
    concurrent creates, a rolled-back create gives its number back (no gaps), and nothing is ever deleted."""
    __tablename__ = "record_counters"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    stem: Mapped[str] = mapped_column(String(60))
    last_value: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_record_counters_stem", "jurisdiction_id", "stem", unique=True),)


class SupportGrant(Tenant, Base):
    """Time-limited read access the county gives to a platform root (T1.4, C11): `grantee_user_id` must be a platform root
    (a trigger checks). A county table (row-level secured); `fyp_app` may insert and set `revoked_at`, nothing else. The grant is
    active from `starts_at` to `ends_at` (at most 72 hours) unless `revoked_at` is set. Every request made under it writes
    an activity row `support.accessed` in the county."""
    __tablename__ = "support_grants"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    grantee_user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    granted_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(String(500))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    # Set (once) when the scheduler queued the "access ends soon" mail to the county's admins (T1.8).
    expiry_notice_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("ends_at > starts_at AND ends_at <= starts_at + interval '72 hours'", name="ck_support_grants_window"),
        CheckConstraint("length(reason) > 0", name="ck_support_grants_reason"),
    )


class UserMfa(Base):
    """A platform root's TOTP second factor (T1.8). Platform table. `secret_enc` is the base32 secret encrypted with
    `MFA_SECRET_KEY` (Fernet), never returned after enrolment; `enabled_at` is null while enrolment is pending (setup done,
    code not yet confirmed); `last_step` is the newest 30-second step already accepted, so a code works once. `fyp_app` can
    insert and update (not delete): turning it off is `scripts/make_root.py --reset-mfa`, as the owner."""
    __tablename__ = "user_mfa"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    secret_enc: Mapped[str] = mapped_column(String(300))
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_step: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class MfaRecoveryCode(Base):
    """One of a root's 10 one-time recovery codes (T1.8): only the sha256 is stored; `used_at` is set when it is spent."""
    __tablename__ = "mfa_recovery_codes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PlatformEvent(Base):
    """The platform audit log (T1.4): logins, password changes, accepted invitations and everything the platform root does. A
    platform table: no jurisdiction, no row-level security. Append-only like `activity`: `fyp_app` has INSERT and SELECT, and a
    trigger refuses UPDATE, DELETE and TRUNCATE (the owner may DELETE only with `app.purge_platform_events = 'on'`). No foreign
    keys: the log outlives users and counties. The payload holds no secret and no password; a failed login has only the sha256
    of the email."""
    __tablename__ = "platform_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_user_id: Mapped[str | None] = mapped_column(String(36))
    event: Mapped[str] = mapped_column(String(60))
    target: Mapped[str | None] = mapped_column(String(100))          # "<type>:<id>", e.g. "jurisdiction:<id>"
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_platform_events_created", "created_at"), Index("ix_platform_events_actor", "actor_user_id"))


class CodeSection(Base):
    """One building-code section in the code library (T2.6, decision P11): the number, the title, our own short summary and key
    values that are facts (thresholds, table references). No code text. A global reference table: no jurisdiction, no row-level
    security; the app role can only SELECT it, the loader (`scripts/load_code_library.py`) writes it as the owner. `edition` is
    "2021" for IBC, CBC and IRC and "7-16" for ASCE 7. `related` holds refs as "<CODE> <edition> <section>"."""
    __tablename__ = "code_sections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(10))                    # IBC | CBC | ASCE7 | IRC
    edition: Mapped[str] = mapped_column(String(10))
    section: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(String(400))
    key_values: Mapped[dict] = mapped_column(JSONB, default=dict)
    related: Mapped[list] = mapped_column(JSONB, default=list)
    source_note: Mapped[str] = mapped_column(String(400))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ux_code_sections_ref", "code", "edition", "section", unique=True),)
