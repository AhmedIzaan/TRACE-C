import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectIn(BaseModel):
    # Lengths match the columns: a longer value is a 422 with the field named, not a database error.
    name: str = Field(max_length=300)
    jurisdiction: str = Field(max_length=200)
    address: str | None = Field(default=None, max_length=300)
    parcel: str | None = Field(default=None, max_length=100)
    permit_type: str | None = Field(default=None, max_length=100)
    permit_numbers: list[str] = Field(default=[], max_length=50)
    scope: str | None = Field(default=None, max_length=20000)
    occupancy: str | None = Field(default=None, max_length=50)
    risk_category: str | None = Field(default=None, max_length=10)
    code_edition: str | None = Field(default=None, max_length=100)
    engineer_name: str | None = Field(default=None, max_length=200)
    engineer_license: str | None = Field(default=None, max_length=50)
    submission_type: Literal["initial", "resubmittal"] = "initial"
    cycle: int = 1
    new_foundations: bool = True
    structural_work: bool = True
    # Answers to the form of the permit type the application pins (T2.3); checked against it. The form columns above are the
    # answers of an application that has none.
    answers: dict | None = None


class SlotFieldOut(BaseModel):
    name: str
    label: str
    answer: Any = None
    shown: str


class SlotOut(BaseModel):
    """A document slot of one application (backend/app/slots.py): `required` is for its answers now, `reason` says why."""
    key: str
    label: str
    kind: Literal["drawings", "report", "other"]
    multiple: bool
    help: str
    if_missing: Literal["blocked", "warning"]
    required: bool
    reason: str | None
    condition: str | None
    fields: list[SlotFieldOut]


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


class UploadIn(BaseModel):
    """A direct upload (T3.4): the slot and the file the browser is about to send to storage."""
    slot: str
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)


class UploadTicket(BaseModel):
    """Where to send the bytes: PUT `url` with the `headers`, then POST /files/{file.id}/complete."""
    file: FileOut
    url: str
    headers: dict
    expires_in: int


class VersionOut(BaseModel):
    id: str
    number: int
    status: Literal["open", "frozen"]
    created_at: datetime
    frozen_at: datetime | None
    files: int


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    kind: str
    file_id: str | None
    status: str
    step: str | None
    progress: float
    error: str | None
    summary: dict
    steps: list = []          # steps asked for; [] = all
    created_at: datetime
    finished_at: datetime | None


class StaffCertification(BaseModel):
    """How the applicant certified an application that staff entered for them (T3.8, D10): on paper, by email, by phone, at the counter, or another way, and on what date."""
    method: Literal["paper", "email", "phone", "in_person", "other"]
    received_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = Field(default=None, max_length=500)


class ProjectNew(ProjectIn):
    """What staff send to create an application. The applicant fields are not part of the application's form (T3.8). `certification` records how an applicant they entered it for certified it."""
    applicant_name: str | None = Field(default=None, max_length=200)
    applicant_email: str | None = Field(default=None, max_length=254)
    certification: StaffCertification | None = None

    @field_validator("applicant_email")
    @classmethod
    def _email(cls, v):
        if v is None or not v.strip():
            return None
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("That is not an email address.")
        return v

    @field_validator("applicant_name")
    @classmethod
    def _name(cls, v):
        return v.strip() or None if v else None


class ProjectOut(ProjectIn):
    applicant_name: str | None = None
    applicant_email: str | None = None
    model_config = ConfigDict(from_attributes=True)
    id: str
    warnings_accepted: bool
    permit_type_id: str | None = None          # the permit type and published config version the application pinned (T2.1); null if none
    config_version_id: str | None = None
    record_number: str | None = None           # the county's number for it (T2.7), given when a permit type is pinned
    state: str = "in_review"                   # draft | in_review (T3.3; T3.6 adds the rest)
    priority: str = "normal"                   # normal | expedited (T5.5)
    processing_failed: bool = False            # submitted or processing, and its newest extraction run failed: staff can retry it (T4.1)
    created_at: datetime


class IntakeReport(BaseModel):
    status: Literal["checking", "blocked", "warnings", "ok"]
    can_extract: bool
    project_checks: list
    files: list[FileOut]


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    file_id: str
    number: int
    width: float
    height: float
    rotation: int
    pdf_words: int
    ocr: str
    ocr_words: int
    image_cover: float
    preview_width: int | None
    preview_height: int | None
    notes: list
    unread: list = []


class BlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    number: int
    source: str
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float | None
    lines: list


class PageDetail(PageOut):
    file_name: str
    slot: str
    blocks: list[BlockOut]


class SearchHit(BaseModel):
    page_id: str
    block_id: str | None      # None when the words match across blocks of the page
    file_name: str
    slot: str
    page: int
    width: float
    height: float
    source: str               # pdf | annotation | ocr | page
    snippet: str              # matched words wrapped in [[ ]]
    boxes: list[list[float]]  # lines holding a query word, display frame points
    rank: float


class DocumentOut(BaseModel):
    """A document in a file (step 2). `parts` (front, body, figures, appendix) come from info."""
    id: str
    file_id: str
    file_name: str
    kind: str
    first_page: int
    last_page: int
    title: str | None
    firm: str | None
    date: str | None
    number: str | None
    parts: list
    info: dict
    flags: list


class ProjectDetail(ProjectOut):
    files: list[FileOut]
    jobs: list[JobOut]
    intake: IntakeReport


class SheetOut(BaseModel):
    """A drawing sheet (step 3). seal: true when a seal was found on the sheet, null when not (yet) seen."""
    id: str
    page_id: str
    file_name: str
    page: int
    number: str | None
    title: str | None
    number_box: list | None
    title_box: list | None
    seal: bool | None
    seal_box: list | None
    sources: dict
    confidence: str
    flags: list
    corrected: dict = {}      # what a reviewer corrected, {field: {old, new, by, at, id, reason}} (T6.6); number and title above are already the corrected ones


class LinkOut(BaseModel):
    """A drawing reference (target = sheet number) or a citation of a report (to_file = the report's file)."""
    id: str
    kind: str
    file_name: str
    page: int
    page_id: str
    box: list | None
    text: str
    target: str | None
    detail: str | None
    parsed: dict
    to_page: int | None
    to_file: str | None
    to_document_id: str | None
    resolved: bool
    info: dict


class StatementOut(BaseModel):
    id: str
    kind: str
    file_name: str
    page: int
    page_id: str
    heading: str | None
    number: str | None
    text: str
    box: list | None
    info: dict


class FactOut(BaseModel):
    """A design value as stated (step 5): topic, value in the topic's unit, and the exact quote and box."""
    id: str
    file_name: str
    document_id: str | None
    page: int
    page_id: str
    topic: str
    value_text: str
    value_num: float | None
    unit: str | None
    condition: str | None
    quote: str
    box: list | None
    source: str
    ok: bool
    info: dict
    corrected: dict = {}      # as for sheets (T6.6): value_text, value_num and unit above are already the corrected ones


class RegionOut(BaseModel):
    """A marked area of a sheet: view, notes block, table, legend, image, title block, seal...
    info has title, scale, description (what it shows), checks and found_by."""
    id: str
    kind: str
    file_name: str
    page: int
    page_id: str
    label: str | None
    box: list | None
    info: dict


class SectionOut(BaseModel):
    id: str
    parent_id: str | None
    order: int
    level: int
    number: str | None
    title: str
    page: int
    page_id: str
    last_page: int
    box: list | None
    source: str


class FindingOut(BaseModel):
    """What an agent found (docs/AGENTS.md §3). Evidence items: {document_id, page_id, box, quote, source, role}."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    agent: str
    agent_version: str
    kind: str
    severity: Literal["issue", "possible", "info"]
    discipline: str
    sentence: str
    evidence: list
    code_ref: dict | None
    fingerprint: str
    group_key: str | None
    status: str
    info: dict
    created_at: datetime
    decision: dict | None = None          # the newest decision on it by a person (T6.2): {decision, reason, edited_sentence, by, by_name, at}
    agent_label: str | None = None


class CodeSectionOut(BaseModel):
    """A code library entry (T2.6): number, title, our own summary, key values that are facts, related refs ("<CODE> <edition> <section>"). No code text."""
    code: str
    edition: str
    section: str
    title: str
    summary: str
    key_values: dict
    related: list[str]
    source_note: str


class CorrectionIn(BaseModel):
    """A reviewer's fix. `version`: the version number it is made on (default: the newest frozen one). `seal`: for a
    `seals.*` field of a sheet, the seal's name as read ("" for a seal with no name)."""
    version: int | None = None
    target: str
    row_id: str
    field: str
    new_value: Any
    seal: str | None = None
    reason: str | None = None
    # The author is the logged-in user (T1.7). A `who` in the body is accepted and ignored (older scripts send one).


class CorrectionOut(BaseModel):
    id: str
    project_id: str
    version_id: str
    version: int
    target: str
    row_id: str
    match_key: dict
    field: str
    old_value: Any
    new_value: Any
    who: str
    reason: str | None
    created_at: datetime
    withdrawn_at: datetime | None
    rechecked: dict = {}           # the agents run again after this change and how many findings each has now (T6.6)


class ActivityOut(BaseModel):
    id: str
    project_id: str | None
    version_id: str | None
    version: int | None
    actor_user_id: str | None
    actor_name: str | None
    actor_kind: str
    event: str
    target_type: str | None
    target_id: str | None
    payload: dict
    created_at: datetime


class ActivityPage(BaseModel):
    items: list[ActivityOut]
    total: int
    limit: int
    offset: int
