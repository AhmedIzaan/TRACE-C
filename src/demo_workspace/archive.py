"""Read-only replay using the existing HMAC and downstream validators, never a worker."""
from pathlib import Path
import threading
from src.demo.contracts import DemoError, checked, load_json, unseal
from src.demo_pipeline.jobs import Jobs
from src.demo_pipeline.contracts import Profile, AuthenticatedArtifacts


def public(value):
    """Do not expose local paths, consent documents or configuration secrets."""
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if k not in {
            'source_path', 'source_pdf', 'png_path', 'image_path', 'authorization', 'policy',
            'code_binding', 'models', 'paddle_cache', 'doctr_cache', 'input_bindings', 'catalog'}}
    if isinstance(value, list): return [public(v) for v in value]
    return value


class Archive:
    def __init__(self, root, registry):
        self.root = Path(root).absolute()
        self.registry = registry

    def reader(self, job):
        if not __import__('re').fullmatch(r'job-[0-9a-f]{24}', job): raise DemoError('UNKNOWN_JOB')
        spec_path = checked(self.root, job+'/spec.json')
        folder = spec_path.parent
        spec = unseal(load_json(spec_path))
        # Never initialize a queue or recover/rewrite a historical job.
        reader = Jobs.__new__(Jobs)
        reader.root = self.root; reader.registry = self.registry
        reader.profile = Profile(**spec['profile']); reader.timeout = spec['parent_timeout']
        checked(self.root, 'artifact.key')  # Read-only archives cannot create a replacement key.
        reader.artifacts = AuthenticatedArtifacts(self.root); reader.lock = threading.RLock()
        reader.known = {job}
        return reader

    def listing(self):
        if not self.root.is_dir(): return []
        result = []
        for p in sorted(self.root.glob('job-*/status.json'))[-30:]:
            try:
                job = p.parent.name; reader = self.reader(job); reader._spec(job)
                state = reader.status(job)
                if state['status'] in ('COMPLETED', 'PARTIAL'):
                    validated = reader.results(job)  # Existing HMAC/source/evidence validation.
                    count = sum(len(s.get('visual_proposals', [])) for s in validated['sides'].values())
                    result.append({**public(state), 'historical': True, 'read_only': True, 'visual_proposal_count': count})
            except (ValueError, OSError, KeyError):
                continue  # Incompatible/tampered runs are never offered as successful replay.
        return result

    def results(self, job):
        reader = self.reader(job)
        value = reader.results(job)
        # Validate original provider checkpoints as well as the authenticated API result.
        from src.structural.visual.contracts import Config, Limits, Mode
        from src.structural.visual.authorization import CloudAuthorization
        from src.structural.visual.run_visual import validate_export
        for role, side in value['sides'].items():
            if not side.get('visual_proposals'): continue
            policy = side['visual_diagnostics']['summary']['policy']
            c = dict(policy['config']); c['mode'] = Mode(c['mode']); c['limits'] = Limits(**c['limits'])
            a = dict(policy['authorization']); a['limits'] = Limits(**a['limits'])
            path, manifest, sample = self.registry.sample(reader._spec(job)['sample_id'])
            from src.demo_pipeline.admission import validate_side
            pdf, _, _ = validate_side(path, manifest, sample, role, self.registry.workspace)
            output = checked(reader._attempt(job), 'visual/'+role+'/execution/provider/visual_summary.json').parent
            validate_export(output, pdf=pdf, tokens=[], config=Config(**c), authorization=CloudAuthorization(**a))
            import json
            rows = [json.loads(line) for line in checked(output, 'visual_requests.jsonl').read_text().splitlines()]
            side['provider_telemetry'] = [r.get('provider_metadata') for r in rows if r.get('provider_metadata')]
        return public({**value, 'historical': True, 'read_only': True,
            'delivery_kind': 'VALIDATED_HISTORICAL_REPLAY', 'localization_review':
            'Model boxes require visual review. Valid coordinates do not establish full-glyph enclosure.'})
