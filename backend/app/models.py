"""Platform tables: projects (the application form), submitted files (one per slot upload), jobs,
and the extraction map, starting with pages and text blocks (step 1).

Boxes are in the display frame (the page as a person sees it, rotation applied), in PDF points.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, Computed, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def new_id():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(300))
    jurisdiction: Mapped[str] = mapped_column(String(200))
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    files: Mapped[list["SubmittedFile"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="SubmittedFile.uploaded_at")
    jobs: Mapped[list["Job"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Job.created_at")


class SubmittedFile(Base):
    __tablename__ = "files"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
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


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str | None] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(20))            # intake | extraction
    status: Mapped[str] = mapped_column(String(20), default="queued")   # queued | running | done | failed
    step: Mapped[str | None] = mapped_column(String(100))
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[dict] = mapped_column(JSONB, default=dict)   # per step: counts, seconds, notes
    gemini_calls: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="jobs")


class Page(Base):
    """One page of one submitted file, as ingested (step 1)."""
    __tablename__ = "pages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)                 # 1-based within the file
    width: Mapped[float] = mapped_column(Float)                  # display frame, points
    height: Mapped[float] = mapped_column(Float)
    rotation: Mapped[int] = mapped_column(Integer, default=0)
    pdf_words: Mapped[int] = mapped_column(Integer, default=0)   # words in the PDF text layer
    ocr: Mapped[str] = mapped_column(String(10), default="none") # none | full | images
    ocr_words: Mapped[int] = mapped_column(Integer, default=0)
    image_cover: Mapped[float] = mapped_column(Float, default=0.0)  # share of the page under large images
    preview_key: Mapped[str | None] = mapped_column(String(300))
    preview_width: Mapped[int | None] = mapped_column(Integer)
    preview_height: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")          # all block text, reading order
    notes: Mapped[list] = mapped_column(JSONB, default=list)     # what could not be read and why
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    __table_args__ = (Index("ix_pages_tsv", "tsv", postgresql_using="gin"),
                      Index("ix_pages_file_number", "file_id", "number", unique=True))


class Block(Base):
    """A block of text on a page: PDF text block, annotation, or OCR block. Lines keep their own boxes."""
    __tablename__ = "blocks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)                 # order on the page
    source: Mapped[str] = mapped_column(String(12))              # pdf | annotation | ocr
    text: Mapped[str] = mapped_column(Text)
    x0: Mapped[float] = mapped_column(Float)
    y0: Mapped[float] = mapped_column(Float)
    x1: Mapped[float] = mapped_column(Float)
    y1: Mapped[float] = mapped_column(Float)
    size: Mapped[float | None] = mapped_column(Float)            # font size of the first line
    lines: Mapped[list] = mapped_column(JSONB, default=list)     # [{text, box, size, dir}]
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    __table_args__ = (Index("ix_blocks_tsv", "tsv", postgresql_using="gin"),)
