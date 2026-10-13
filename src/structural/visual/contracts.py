"""Versioned independent visual contracts; a valid proposal is never evidence."""
from dataclasses import asdict, dataclass
from enum import Enum
import math

from ..context_schema import canonical, identifier

VERSION = 'TRACE_C_VISUAL_V1'
PROMPT_VERSION = 'bounded-observations-1'


class Mode(str, Enum):
    DISABLED = 'DISABLED'
    MOCK = 'MOCK'
    LIVE = 'LIVE'


class Status(str, Enum):
    PROPOSED = 'PROPOSED'
    REVIEW_REQUIRED = 'REVIEW_REQUIRED'
    UNSUPPORTED = 'UNSUPPORTED'
    PROVIDER_ERROR = 'PROVIDER_ERROR'
    BUDGET_EXHAUSTED = 'BUDGET_EXHAUSTED'
    NOT_AUTHORIZED = 'NOT_AUTHORIZED'
    DEFERRED = 'DEFERRED'
    DISABLED = 'DISABLED'


TASKS = ('OCR_DISAGREEMENT', 'TABLE', 'NOTE', 'ANNOTATION')


@dataclass(frozen=True)
class Limits:
    per_run: int = 8
    per_document: int = 4
    per_page: int = 2
    per_region: int = 1
    per_minute: int = 4
    image_pixels: int = 1_000_000
    image_bytes: int = 2_000_000
    input_tokens: int = 4096
    output_tokens: int = 1024
    response_bytes: int = 16_384
    observations: int = 32
    concurrency: int = 1
    retries: int = 0
    timeout_seconds: float = 10
    total_seconds: float = 60
    memory_mb: int = 512

    def __post_init__(self):
        for name, value in asdict(self).items():
            if name.endswith('seconds'):
                if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                    raise ValueError('Invalid visual time limit')
            elif type(value) is not int or value < (0 if name == 'retries' else 1):
                raise ValueError('Invalid visual limit')
        if self.concurrency != 1 or self.retries > 2:
            raise ValueError('Phase 3A supports sequential requests and at most two retries')


@dataclass(frozen=True)
class Config:
    mode: Mode = Mode.DISABLED
    model: str = 'offline-fixture-v1'
    provider: str = 'mock'
    limits: Limits = Limits()
    padding_points: float = 18

    def __post_init__(self):
        Mode(self.mode)
        if self.provider not in ('mock', 'gemini') or not self.model.strip() or len(self.model) > 128:
            raise ValueError('Invalid visual provider/model configuration')
        if not math.isfinite(self.padding_points) or self.padding_points < 0:
            raise ValueError('Invalid visual padding')
        if self.mode == Mode.MOCK and self.provider != 'mock':
            raise ValueError('Mock mode requires an offline mock provider')


@dataclass(frozen=True)
class Authorization:
    document_id: str
    document_sha256: str
    provider: str
    external_transmission: bool
    scope: str
    limits: Limits

    def permits(self, source, config):
        return (type(self.external_transmission) is bool
                and self.document_id == source['document_id']
                and self.document_sha256 == source['document_sha256']
                and self.provider == config.provider and self.scope == 'BOUNDED_IMAGE_CROPS_ONLY'
                and self.external_transmission == (config.mode == Mode.LIVE)
                and all(asdict(config.limits)[k] <= v for k, v in asdict(self.limits).items()))


@dataclass(frozen=True)
class Selection:
    source: dict
    bbox_pdf: tuple
    region_id: str
    task: str
    reason: str
    token_ids: tuple = ()

    def manifest(self):
        body = asdict(self)
        return {'selection_id': identifier('visual-selection-', body), **body}


@dataclass(frozen=True)
class Request:
    manifest: dict
    image_path: str
    render: dict
    tokens: tuple

    @property
    def request_id(self):
        return self.manifest['request_id']


class ProviderFailure(Exception):
    """Only a fixed code is exported; transport exception text is never persisted."""
    CODES = {'AUTHENTICATION', 'QUOTA', 'RATE_LIMIT', 'TIMEOUT', 'TRANSPORT', 'MALFORMED',
             'LIVE_UNAVAILABLE', 'MEMORY', 'NETWORK_BLOCKED', 'NOT_AUTHORIZED',
             'MODEL_UNAVAILABLE', 'SAFETY_REJECTION', 'DEPENDENCY_UNAVAILABLE', 'INPUT_BUDGET',
             'INVALID_REQUEST', 'PROVIDER_UNAVAILABLE', 'SDK_CONTRACT', 'SOURCE_INVALID'}

    def __init__(self, code, *, retry_after=0, diagnostics=None):
        from .failure_diagnostics import validate_diagnostic
        self.diagnostics = validate_diagnostic(diagnostics) if diagnostics is not None else None
        self.code = code if code in self.CODES else 'TRANSPORT'
        self.retry_after = retry_after if type(retry_after) in (int, float) and math.isfinite(retry_after) and retry_after >= 0 else 0
        super().__init__(self.code)


class SourceFailure(ProviderFailure, ValueError):
    """Source rejection retains the adapter's existing ValueError contract."""


def decision(selection, status, reason, **metadata):
    return {'schema_version': 1, 'artifact_type': VERSION, 'selection': selection.manifest(),
            'status': status, 'reason_codes': [reason], 'comparison_ready': False,
            'engineering_verified': False, 'evidence_status': 'VISUAL_PROPOSAL_ONLY', **metadata}
