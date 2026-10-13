"""Exact crop consent and explicit, narrowly scoped credential loading."""
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import shlex

from .contracts import Authorization, Limits, Mode
from .coordinates import COORDINATE_VERSION
from .normalized_coordinates import NORMALIZED_VERSION


def load_key(workspace):
    """Read only GEMINI_API_KEY from the specified owner's .env; no expansion.

    Existing process environment wins. No search, shell execution, interpolation,
    credential serialization or changes to the owner's file.
    """
    if os.environ.get('GEMINI_API_KEY'):
        return True
    path = Path(workspace) / '.env'
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 65536:
        return False
    try:
        for line in path.read_text().splitlines():
            match = re.fullmatch(r'\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*(.*?)\s*', line)
            if match:
                pieces = shlex.split(match[1], comments=True)
                if len(pieces) == 1 and pieces[0] and not any(c in pieces[0] for c in '\r\n\x00'):
                    os.environ['GEMINI_API_KEY'] = pieces[0]
                    return True
    except (OSError, UnicodeError, ValueError):
        return False
    return False


def pilot_limits():
    return Limits(per_run=3, per_document=3, per_page=3, per_region=1,
                  per_minute=3, retries=0, timeout_seconds=30, total_seconds=120)


@dataclass(frozen=True)
class CloudAuthorization(Authorization):
    """An owner-reviewed pilot, not permission inferred from a local OCR run."""
    pilot_id: str = ''
    model: str = ''
    approved_crops: dict = field(default_factory=dict)  # selection ID -> PNG SHA256
    owner_approved: bool = False
    free_tier_data_use_accepted: bool = False
    operator_confirmed: bool = False
    transmit_source_observations: bool = False
    coordinate_contract_version: str = COORDINATE_VERSION

    def permits_selection(self, selection, config):
        digest = self.approved_crops.get(selection.manifest()['selection_id'])
        return (self.permits(selection.source, config) and config.mode == Mode.LIVE
                and config.provider == 'gemini' and self.model == config.model
                and self.coordinate_contract_version in (COORDINATE_VERSION, NORMALIZED_VERSION)
                and isinstance(self.pilot_id, str) and bool(self.pilot_id.strip())
                and self.owner_approved is True and self.operator_confirmed is True
                and self.free_tier_data_use_accepted is True
                and isinstance(digest, str) and re.fullmatch('[0-9a-f]{64}', digest) is not None
                and len(self.approved_crops) <= 3
                and config.limits.per_run <= 3 and config.limits.per_document <= 3
                and self.limits.per_run <= 3 and self.limits.per_document <= 3
                and config.limits.retries == 0 and self.limits.retries == 0)

    def permits_request(self, request, config):
        from .contracts import Selection
        selected = dict(request.manifest['selection']); selected.pop('selection_id')
        return (self.permits_selection(Selection(**selected), config)
                and request.manifest.get('provider_coordinate_contract', COORDINATE_VERSION) == self.coordinate_contract_version
                and self.approved_crops[request.manifest['selection']['selection_id']]
                    == request.manifest['crop_sha256'])
