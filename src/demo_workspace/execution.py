"""Explicit new attempts over the existing bounded queue; legacy POST stays idempotent."""
from dataclasses import asdict
from pathlib import Path
import time
import uuid

from src.demo.contracts import DemoError, save_json, seal, identifier
from src.demo_pipeline.admission import validate_side
from src.demo_pipeline.contracts import STAGES, code_binding, model_binding
from src.demo_pipeline.jobs import Jobs
from src.ocr.rendering import sha256_file


def workspace_binding():
    return {p.name: sha256_file(p) for p in sorted(Path(__file__).parent.glob('*.py'))}


class WorkspaceJobs(Jobs):
    def new_attempt(self, sample_id):
        # The lock coalesces simultaneous clicks into one active job. A subsequent
        # terminal run gets a new identity and its own empty inference directory.
        with self.lock:
            if self.closed:
                raise DemoError('JOB_SERVICE_CLOSED')
            for job in self.known:
                state = self.status(job)
                if state['sample_id'] == sample_id and state['status'] in {'QUEUED', 'RUNNING'}:
                    return {**state, 'reused': True, 'reuse_kind': 'EXISTING_ACTIVE_JOB'}
            if len(self.pending) + len(self.active) >= self.max_pending:
                raise DemoError('QUEUE_FULL')
            path, manifest, sample = self.registry.sample(sample_id)
            for role in sample['sides']:
                validate_side(path, manifest, sample, role, self.registry.workspace)
            spec = {'sample_id': sample_id, 'dataset_id': manifest['dataset_id'],
                'sides': sorted(sample['sides']), 'manifest_sha256': manifest['integrity_sha256'],
                'profile': asdict(self.profile), 'code_binding': code_binding(),
                'models': model_binding(self.registry.workspace, self.profile),
                'visual_policy': self.visual_service.policy_id, 'parent_timeout': self.timeout,
                'workspace_binding': workspace_binding(), 'execution_intent': 'NEW_EXTRACTION_ATTEMPT',
                'run_identity': uuid.uuid4().hex}
            job = identifier('job-', spec)
            self._dir(job).mkdir(mode=0o700)
            save_json(self._dir(job) / 'spec.json', seal(spec))
            state = {'job_id': job, 'sample_id': sample_id, 'dataset_id': manifest['dataset_id'],
                'status': 'QUEUED', 'stage': 'PIPELINE_PLAN', 'completed_sides': [],
                'partial_results_available': False, 'failure_reason': None, 'created_at': time.time(),
                'started_at': None, 'finished_at': None, 'result_sha256': None, 'reused': False,
                'attempt': 1, 'execution_intent': 'NEW_EXTRACTION_ATTEMPT',
                'planned_stages': {role: list(STAGES) for role in spec['sides']}}
            self._save(state)
            self.known.add(job)
            self.pending.append(job)
            self.event.set()
            return state

    def _spec(self, job):
        spec = super()._spec(job)
        if 'workspace_binding' in spec and spec['workspace_binding'] != workspace_binding():
            raise DemoError('JOB_BINDING_CHANGED')
        if 'workspace_binding' in spec and spec['visual_policy'] != self.visual_service.policy_id:
            raise DemoError('JOB_BINDING_CHANGED')
        return spec


class JournalVisualService:
    """Observe the existing automatic provider boundary, never replace its checks."""
    def __init__(self, service):
        self.service = service
        self.policy_id = service.policy_id

    def cancel(self, job):
        self.service.cancel(job)

    def __call__(self, path, manifest, sample, role, workspace, output, pilots, side):
        from src.demo_pipeline.contracts import AuthenticatedArtifacts
        output = Path(output)
        attempt = output.parent.parent
        store = AuthenticatedArtifacts(attempt.parent.parent)
        progress = store.read(attempt / 'progress.json')
        stage = next(s for s in side['stages'] if s['stage'] == 'GEMINI_VISUAL')
        start = time.time()
        stage.update(status='RUNNING', started_at=start, finished_at=None,
                     runtime_seconds=None, execution_kind='AUTHORIZATION_AND_PROVIDER_BOUNDARY',
                     safe_reason_code=None)
        progress['stages'][role] = side['stages']
        side.setdefault('stage_history', []).append(dict(stage))
        store.write(attempt / 'progress.json', progress)
        # Make validated offline observations available during provider work.
        partial = store.read(attempt / 'partial.json')
        partial['sides'][role] = side
        store.write(attempt / 'partial.json', partial)
        try:
            result = self.service(path, manifest, sample, role, workspace, output, pilots, side)
            stage.update(status=result['status'], execution_kind=result.get('execution_kind', 'SOURCE_AUTHORIZED_PROVIDER'),
                         safe_reason_code=result.get('reason'))
            return result
        except Exception as error:
            stage.update(status='FAILED', safe_reason_code=str(error) if isinstance(error, DemoError)
                         and str(error) in {'ADMISSION_CONSUMED', 'NOT_AUTHORIZED', 'VISUAL_CROP_CHANGED'}
                         else 'PROVIDER_BOUNDARY_FAILED')
            raise
        finally:
            stage.update(finished_at=time.time(), runtime_seconds=time.time() - start)
            side.setdefault('stage_history', []).append(dict(stage))
