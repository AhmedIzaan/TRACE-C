"""Protected operator configuration only. HTTP requests never load this file."""
from pathlib import Path
from src.demo.contracts import DemoError, checked, load_json, unseal
from src.demo_pipeline.visual import Consent, VisualService, register_entry, preflight
from src.structural.visual.contracts import Config, Limits, Mode
from src.structural.visual.authorization import CloudAuthorization


def load_visual_service(policy_path, registry):
    """Load already approved consent; never create/renew consent or reset admissions."""
    root = registry.workspace
    path = Path(policy_path).absolute()
    try:
        path = checked(root, str(path.relative_to(root)))
        raw = unseal(load_json(path))
        if set(raw) != {'schema_version', 'consents'} or raw['schema_version'] != 1:
            raise ValueError()
        if not isinstance(raw['consents'], list) or not 1 <= len(raw['consents']) <= 5:
            raise ValueError()
        consents = {}
        for entry in raw['consents']:
            c = dict(entry['config'])
            c['mode'] = Mode(c['mode'])
            c['limits'] = Limits(**c['limits'])
            config = Config(**c)
            if config.mode != Mode.LIVE:
                raise ValueError()
            a = dict(entry['authorization'])
            a['limits'] = Limits(**a['limits'])
            consent = Consent(entry['sample_id'], entry['role'], entry['crop_sha256'],
                entry['expires_at'], CloudAuthorization(**a), config)
            p, m, s = registry.sample(consent.sample_id)
            registered, selection, _ = register_entry(p, m, s, consent.role, root)
            preflight(registered, selection, consent)
            if consent.sample_id in consents:
                raise ValueError()
            consents[consent.sample_id] = consent
        return VisualService(consents, allow_live=True,
            pilot_directory=root / 'outputs/demo_pipeline_visual_pilots')
    except Exception:
        raise DemoError('INVALID_OPERATOR_VISUAL_POLICY') from None
