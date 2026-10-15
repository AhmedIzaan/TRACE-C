"""Local demo contracts and filesystem admission; no provider or credential access."""
from dataclasses import dataclass, asdict
import hashlib
import json
import math
from pathlib import Path
import re

from src.ocr.checkpoints import _durable_write
from src.ocr.rendering import sha256_file
from src.structural.context_schema import canonical, identifier

VERSION = 'TRACE_C_DEMO_SAMPLES_V1'
ROLES = ('geotechnical', 'structural')
PAIR_STATES = {'CANDIDATE_PAIR', 'SINGLE_SIDED', 'MULTIPLE_CANDIDATES', 'SCOPE_UNRESOLVED', 'GEOMETRY_UNAVAILABLE'}


class DemoError(ValueError):
    """Safe predefined failure codes only. Never forward source/SDK exceptions."""


@dataclass(frozen=True)
class PreparationConfig:
    max_samples: int = 5
    max_alternatives: int = 20
    padding_points: float = 18
    max_pixels: int = 4_000_000
    max_image_bytes: int = 8_000_000
    dpi: int = 300

    def __post_init__(self):
        if (type(self.max_samples) is not int or not 1 <= self.max_samples <= 20 or
            type(self.max_alternatives) is not int or not 1 <= self.max_alternatives <= 50 or
            not math.isfinite(self.padding_points) or not 0 <= self.padding_points <= 72 or
            not 1 <= self.max_pixels <= 16_000_000 or not 1 <= self.max_image_bytes <= 16_000_000 or self.dpi != 300):
            raise DemoError('INVALID_PREPARATION_LIMITS')


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def checked(root, relative, *, exists=True):
    root = Path(root).absolute()
    rel = Path(relative)
    if rel.is_absolute() or not rel.parts or any(p in {'..', '.'} for p in rel.parts) or 'test_data' in {p.casefold() for p in rel.parts}:
        raise DemoError('UNSAFE_PATH')
    target = root / rel
    # Reject symlinks at any level, even if they currently point inside the root.
    if any(p.is_symlink() for p in (target, *target.parents)):
        raise DemoError('SYMLINK_PATH')
    if not target.resolve().is_relative_to(root.resolve()):
        raise DemoError('PATH_ESCAPE')
    if exists and not target.is_file():
        raise DemoError('ARTIFACT_MISSING')
    return target


def load_json(path, max_bytes=8_000_000):
    path = Path(path)
    if path.stat().st_size > max_bytes:
        raise DemoError('ARTIFACT_TOO_LARGE')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise DemoError('DUPLICATE_JSON_KEY')
            result[key] = value
        return result
    try:
        return json.loads(path.read_text(), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(DemoError('NONFINITE_JSON')))
    except (UnicodeError, json.JSONDecodeError):
        raise DemoError('INVALID_JSON') from None


def save_json(path, value):
    path = Path(path)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents): raise DemoError('SYMLINK_PATH')
    _durable_write(path, canonical(value)+'\n')


def seal(body, key='integrity_sha256'):
    return json.loads(canonical({**body, key: digest(body)}))


def unseal(value, key='integrity_sha256'):
    body = {k: v for k,v in value.items() if k != key}
    if value.get(key) != digest(body): raise DemoError('ARTIFACT_INTEGRITY')
    return body


def box_ok(box, width, height):
    if (not isinstance(box, (tuple, list)) or len(box) != 4 or
        any(type(v) not in (int,float) or not math.isfinite(v) for v in box) or
        not 0 <= box[0] < box[2] <= width or not 0 <= box[1] < box[3] <= height):
        raise DemoError('INVALID_PAGE_COORDINATES')


def inside(inner, outer):
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def bounds(polygon):
    return [min(p[0] for p in polygon), min(p[1] for p in polygon), max(p[0] for p in polygon), max(p[1] for p in polygon)]


def code_binding():
    root = Path(__file__).resolve().parents[2]
    files = [*Path(__file__).parent.glob('*.py'), * (root/'apps/api').glob('*.py')]
    files += [root/p for p in ('src/ocr/artifacts.py','src/ocr/rendering.py','src/evidence/extract_evidence.py',
        'src/evidence/rules.py','src/evidence/grounding.py','src/structural/discovery.py',
        'src/structural/semantic_schema.py','src/structural/semantic_observations.py',
        'src/structural/relations.py','src/structural/context_assembly.py')]
    return {str(p.relative_to(root)):sha256_file(p) for p in sorted(files)}


def validate_manifest_shape(value):
    unseal(value)
    if (set(value) != {'schema_version','artifact_type','dataset_id','project_id','sources','samples',
                       'config','preparation_binding','input_bindings','omissions','integrity_sha256'} or
        value['schema_version'] != 1 or value['artifact_type'] != VERSION or
        not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', value['dataset_id']) or
        not isinstance(value['samples'],list) or len(value['samples']) > 20):
        raise DemoError('INVALID_MANIFEST_SCHEMA')
    PreparationConfig(**value['config'])
    ids = set()
    for s in value['samples']:
        if (s['sample_id'] != identifier('sample-', {k:v for k,v in s.items() if k!='sample_id'}) or
            s['sample_id'] in ids or s['pairing_status'] not in PAIR_STATES or
            not s['sides'] or set(s['sides'])-set(ROLES)):
            raise DemoError('INVALID_SAMPLE_SCHEMA')
        if set(s)!={'sample_id','topic','sides','alternatives','pairing_status','unresolved_reasons','dataset_id','project_id'}:
            raise DemoError('UNEXPECTED_SAMPLE_FIELDS')
        side_fields={'source_role','page_number','page_width_points','page_height_points','page_rotation_degrees',
            'coordinate_frame','crop_bbox_pdf','anchor_bbox_pdf','source_candidate_ids','source_token_ids',
            'source_text','anchor_text','polygon_pdf','extraction_method','selection_rationale','validation',
            'png_path','png_sha256','pixel_width','pixel_height','render'}
        if any(set(side)!=side_fields for side in s['sides'].values()):raise DemoError('INVALID_SIDE_SCHEMA')
        ids.add(s['sample_id'])
