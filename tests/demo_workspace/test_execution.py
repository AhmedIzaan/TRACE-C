"""Fresh bounded attempts and automatic provider scheduling; fake readers only."""
from dataclasses import replace, asdict
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from src.demo_workspace.api import create_app
from src.demo_workspace.operator_policy import load_visual_service
from src.demo_pipeline.contracts import Profile, STAGES
from src.demo_pipeline.visual import VisualService
from src.demo.contracts import DemoError, load_json, save_json, seal
from tests.demo_pipeline.test_pipeline import fixture, fake_launcher
from tests.demo_pipeline import test_pipeline as helpers


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture(self.root)
        self.app = create_app(sample_root=self.root/'prepared', job_root=self.root/'jobs',
            workspace=self.root, profile=Profile(diagnostic_ocr=True), launcher=fake_launcher)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(lambda: self.client.__exit__(None, None, None))
        self.path, self.m = self.app.state.registry.dataset('synthetic')
        self.sample = next(s for s in self.m['samples'] if 'structural' in s['sides'])

    def submit(self, fresh=True):
        r = self.client.post('/api/v1/extractions' + ('?execution=new_attempt' if fresh else ''),
            json={'sample_id': self.sample['sample_id']})
        self.assertEqual(r.status_code, 202, r.text)
        return r.json()

    def wait(self, job):
        until = time.monotonic() + 35
        while time.monotonic() < until:
            r = self.client.get('/api/v1/extractions/'+job).json()
            if r['status'] in {'COMPLETED', 'PARTIAL', 'FAILED', 'CANCELLED'}:
                return r
            time.sleep(.04)
        self.fail('Fake bounded job timed out')

    def test_new_attempt_is_distinct_and_idempotent_post_is_preserved(self):
        a = self.submit(False)
        self.wait(a['job_id'])
        replay = self.submit(False)
        self.assertEqual(a['job_id'], replay['job_id'])
        self.assertTrue(replay['reused'])
        fresh = self.submit()
        self.assertNotEqual(a['job_id'], fresh['job_id'])
        self.assertFalse(fresh['reused'])
        self.assertIn('GEMINI_VISUAL', fresh['planned_stages']['structural'])
        state = self.wait(fresh['job_id'])
        self.assertEqual(state['status'], 'COMPLETED', state)
        result = self.client.get('/api/v1/extractions/'+fresh['job_id']+'/results').json()
        stages = {s['stage']:s for s in result['sides']['structural']['stages']}
        for name in ('PADDLE_OCR', 'DOCTR_VERIFICATION'):
            self.assertEqual(stages[name]['execution_kind'], 'FRESH_INFERENCE')
        self.assertEqual(stages['GEMINI_VISUAL']['status'], 'NOT_AUTHORIZED')
        self.assertIsNotNone(stages['GEMINI_VISUAL']['runtime_seconds'])
        self.assertTrue((self.root/'jobs'/a['job_id']/'attempt-0001/results.json').is_file())

    def test_simultaneous_clicks_coalesce_into_the_active_job(self):
        jobs = self.app.state.jobs
        # Keep the worker from picking the queued job until both submissions return.
        with jobs.lock:
            a = jobs.new_attempt(self.sample['sample_id'])
            b = jobs.new_attempt(self.sample['sample_id'])
        self.assertEqual(a['job_id'], b['job_id'])
        self.assertEqual(b['reuse_kind'], 'EXISTING_ACTIVE_JOB')

    def test_invalid_request_controls_are_rejected(self):
        for field in ('allow_cloud', 'model', 'enable_ocr', 'source_path'):
            r = self.client.post('/api/v1/extractions?execution=new_attempt',
                json={'sample_id':self.sample['sample_id'], field:True})
            self.assertEqual(r.status_code, 422)
        r = self.client.post('/api/v1/extractions?execution=bypass',
            json={'sample_id':self.sample['sample_id']})
        self.assertEqual(r.status_code, 422)

    def test_new_attempt_revalidates_source(self):
        with (self.root/'structural.pdf').open('ab') as f:
            f.write(b'tampered')
        r = self.client.post('/api/v1/extractions?execution=new_attempt',
            json={'sample_id':self.sample['sample_id']})
        self.assertEqual(r.status_code, 409)
        self.assertFalse(self.app.state.jobs.known)

    def test_workspace_policy_change_rejects_resume(self):
        job = self.submit()['job_id']
        self.wait(job)
        with patch('src.demo_workspace.execution.workspace_binding', return_value={'changed':'x'}):
            with self.assertRaises(DemoError):
                self.app.state.jobs._spec(job)

    def test_authorized_mock_is_automatic_and_fresh_job_cannot_reset_consumed_admission(self):
        # Existing source-grounded mock contract, not a mock of the orchestrator.
        _, _, _, consent = helpers.VisualTests.consent(self)
        self.app.state.jobs.visual_service.service = VisualService(
            {self.sample['sample_id']:consent}, mock_provider=helpers.VisualTests.provider(self))
        self.app.state.jobs.visual_service.policy_id = self.app.state.jobs.visual_service.service.policy_id
        job = self.submit()['job_id']
        state = self.wait(job)
        self.assertEqual(state['status'], 'COMPLETED', state)
        r = self.client.get('/api/v1/extractions/'+job+'/results')
        self.assertEqual(r.status_code, 200, r.text)
        side = r.json()['sides']['structural']
        self.assertTrue(side['visual_proposals'])
        self.assertTrue(all(p['status']=='REVIEW_REQUIRED' and
            p['evidence_status']=='VISUAL_PROPOSAL_ONLY' for p in side['visual_proposals']))
        self.assertFalse(side['engineering_verified'])
        self.assertEqual(r.json()['cloud_requests'], 0)
        self.assertEqual(side['visual_diagnostics']['execution_kind'], 'MOCK_ONLY')
        other = self.submit()['job_id']
        self.assertNotEqual(other, job)
        self.assertEqual(self.wait(other)['status'], 'PARTIAL')
        result = self.client.get('/api/v1/extractions/'+other+'/results').json()
        gemini = next(s for s in result['sides']['structural']['stages'] if s['stage']=='GEMINI_VISUAL')
        self.assertEqual(gemini['safe_reason_code'], 'ADMISSION_CONSUMED')
        self.assertFalse(result['sides']['structural']['visual_proposals'])

    def test_operator_config_does_not_create_authorization_or_pilot(self):
        target = self.root/'invalid-policy.json'
        save_json(target, seal({'schema_version':1, 'consents':[]}))
        with self.assertRaises(DemoError):
            load_visual_service(target, self.app.state.registry)
        self.assertFalse((self.root/'outputs/demo_pipeline_visual_pilots').exists())

    def test_operator_loads_prior_exact_consent_without_provider_initialization(self):
        from src.structural.visual.authorization import CloudAuthorization
        from src.structural.visual.contracts import Mode
        from src.structural.visual.normalized_coordinates import NORMALIZED_VERSION
        _, entry, selection, consent = helpers.VisualTests.consent(self)
        config = replace(consent.config, mode=Mode.LIVE, provider='gemini', model='fake-test-model')
        auth = CloudAuthorization(selection.source['document_id'],selection.source['document_sha256'],
            'gemini',True,'BOUNDED_IMAGE_CROPS_ONLY',config.limits,pilot_id='synthetic-only',
            model=config.model,approved_crops={selection.manifest()['selection_id']:entry['crop_sha256']},
            owner_approved=True,free_tier_data_use_accepted=True,operator_confirmed=True,
            coordinate_contract_version=NORMALIZED_VERSION)
        consent=replace(consent, config=config, authorization=auth)
        target=self.root/'approved-policy.json'
        save_json(target,seal({'schema_version':1,'consents':[asdict(consent)]}))
        with patch('socket.socket.connect',side_effect=AssertionError('Network prohibited')):
            service=load_visual_service(target,self.app.state.registry)
        self.assertTrue(service.allow_live)
        self.assertEqual(service.consents[consent.sample_id],consent)
        self.assertFalse(service.pilot_directory.exists())
        # The standard launcher discovers this exact-source policy itself;
        # startup and GET never initialize a provider or submit inference.
        default=self.root/'outputs/demo_workspace_gemini_policy.json'
        default.parent.mkdir(parents=True,exist_ok=True)
        save_json(default,seal({'schema_version':1,'consents':[asdict(consent)]}))
        with patch('socket.socket.connect',side_effect=AssertionError('Network prohibited')):
            with TestClient(create_app(sample_root=self.root/'prepared',job_root=self.root/'auto-jobs',
                    workspace=self.root,launcher=fake_launcher)) as client:
                configured=client.app.state.jobs.visual_service.service
                self.assertTrue(configured.allow_live)
                self.assertEqual(configured.consents[consent.sample_id],consent)
                self.assertEqual(client.get('/api/v1/datasets').status_code,200)
        self.assertFalse(service.pilot_directory.exists())
        with TestClient(create_app(sample_root=self.root/'prepared',job_root=self.root/'offline-jobs',
                workspace=self.root,launcher=fake_launcher,visual_service=VisualService())) as client:
            self.assertFalse(client.app.state.jobs.visual_service.service.allow_live)
        bad=asdict(replace(consent,crop_sha256='0'*64))
        save_json(target,seal({'schema_version':1,'consents':[bad]}))
        with self.assertRaises(DemoError):load_visual_service(target,self.app.state.registry)
