from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

Slot = Literal["drawings", "geotech_report", "structural_calcs", "correction_response", "other"]


class ProjectIn(BaseModel):
    name: str
    jurisdiction: str
    address: str | None = None
    parcel: str | None = None
    permit_type: str | None = None
    permit_numbers: list[str] = []
    scope: str | None = None
    occupancy: str | None = None
    risk_category: str | None = None
    code_edition: str | None = None
    engineer_name: str | None = None
    engineer_license: str | None = None
    submission_type: Literal["initial", "resubmittal"] = "initial"
    cycle: int = 1
    new_foundations: bool = True
    structural_work: bool = True


class FileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    slot: str
    note: str | None
    name: str
    sha256: str
    size: int
    pages: int | None
    status: str
    checks: list
    info: dict
    uploaded_at: datetime


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    kind: str
    file_id: str | None
    status: str
    step: str | None
    progress: float
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class ProjectOut(ProjectIn):
    model_config = ConfigDict(from_attributes=True)
    id: str
    warnings_accepted: bool
    created_at: datetime


class IntakeReport(BaseModel):
    status: Literal["checking", "blocked", "warnings", "ok"]
    can_extract: bool
    project_checks: list
    files: list[FileOut]


class ProjectDetail(ProjectOut):
    files: list[FileOut]
    jobs: list[JobOut]
    intake: IntakeReport
