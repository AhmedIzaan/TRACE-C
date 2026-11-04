"""Platform tables for A0: projects (the application form), submitted files (one per slot upload), jobs.

Extraction tables (documents, pages, regions, blocks, facts...) arrive in A1 as new migrations.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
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
    gemini_calls: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="jobs")
