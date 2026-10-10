"""Independent context contracts. SUPPORTED describes a link, never a claim."""
from dataclasses import asdict, dataclass
from enum import Enum
import hashlib
import json


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def identifier(prefix, value):
    return prefix + hashlib.sha256(canonical(value).encode()).hexdigest()[:24]


class State(str, Enum):
    OBSERVED = 'OBSERVED'
    SUPPORTED = 'SUPPORTED'
    REVIEW = 'REVIEW'
    UNRESOLVED = 'UNRESOLVED'
    COMPETING = 'COMPETING'


class Kind(str, Enum):
    LINE = 'LINE'
    NOTE_BLOCK = 'NOTE_BLOCK'
    SECTION = 'SECTION'
    TABLE = 'TABLE'
    ROW = 'ROW'
    COLUMN = 'COLUMN'
    CELL = 'CELL'
    QUANTITY = 'QUANTITY'
    UNIT = 'UNIT'
    CONDITION = 'CONDITION'
    FOOTNOTE = 'FOOTNOTE'


class Link(str, Enum):
    CONTAINS = 'CONTAINS'
    CONTINUES = 'CONTINUES'
    HEADER_TO_CELL = 'HEADER_TO_CELL'
    ROW_IDENTIFIER = 'ROW_IDENTIFIER'
    QUANTITY_TO_UNIT = 'QUANTITY_TO_UNIT'
    FOOTNOTE_APPLIES = 'FOOTNOTE_APPLIES'
    CONDITION_APPLIES = 'CONDITION_APPLIES'


@dataclass(frozen=True)
class ContextObject:
    kind: Kind
    state: State
    source: dict
    citations: tuple[dict, ...]
    data: dict
    reason_codes: tuple[str, ...] = ()

    def to_dict(self):
        body = {**asdict(self), 'record_type': 'OBJECT'}
        return envelope(body, 'context-')


@dataclass(frozen=True)
class Relationship:
    kind: Link
    state: State
    source: dict
    citations: tuple[dict, ...]
    from_id: str
    target_ids: tuple[str, ...]
    data: dict
    reason_codes: tuple[str, ...] = ()

    def to_dict(self):
        body = {**asdict(self), 'record_type': 'RELATIONSHIP'}
        return envelope(body, 'relationship-')


def envelope(body, prefix):
    body = json.loads(canonical(body))
    return {'schema_version': 1, 'artifact_type': 'TRACE_C_STRUCTURAL_CONTEXT_V1',
            'id': identifier(prefix, body), **body,
            'comparison_ready': False, 'engineering_verified': False,
            'evidence_status': 'ASSEMBLED_CONTEXT_ONLY'}


@dataclass(frozen=True)
class AssemblyConfig:
    max_tokens_per_page: int = 10000
    max_note_lines: int = 32
    max_table_cells: int = 2000

    def __post_init__(self):
        if any(type(v) is not int or v <= 0 for v in asdict(self).values()):
            raise ValueError('Context limits must be positive integers')
