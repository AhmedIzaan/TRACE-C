"""Phase 3B synthetic PDF and fake SDK/HTTP tests. No live requests or real keys."""
import copy
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import socket
import sys
from types import SimpleNamespace as NS, ModuleType
import unittest
from unittest.mock import patch

import pymupdf as fitz

from src.ocr.checkpoints import CheckpointError, _durable_write
from src.ocr.rendering import sha256_file
from src.structural.context_schema import canonical
from src.structural.visual.authorization import CloudAuthorization, load_key, pilot_limits
from src.structural.visual.contracts import Authorization, Config, Mode, ProviderFailure
from src.structural.visual.gemini import LiveGeminiAdapter, LiveFactory, adapt, prompt, error_code
from src.structural.visual.providers import MockProvider
from src.structural.visual.requests import prepare_request
from src.structural.visual.run_visual import execute, validated_result, FILES
from src.structural.visual.samples import register, load_sample, run_sample, inspect_result, sample_report
from src.structural.visual.run_sample import main
from src.structural.router import RunBudget, RoutingPolicy
from tests.structural import test_visual_provider as fixtures


def response(raw='{"observations":[]}', finish='STOP', usage=None):
    return NS(candidates=[NS(finish_reason=finish,content=NS(parts=[NS(text=raw,thought=False)]))],
              prompt_feedback=None,usage_metadata=usage or NS(prompt_token_count=42,candidates_token_count=12,
                                                          total_token_count=54,thoughts_token_count=0))


class FakeSDK:
    def __init__(self, reply=None, error=None):
        self.reply=reply or response(); self.error=error; self.calls=[]; self.options=[]
        outer=self
        class Client:
            def __init__(self, **kwargs):
                outer.options.append(kwargs); self.models=self
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def generate_content(self,**kwargs):
                outer.calls.append(kwargs)
                if outer.error: raise outer.error
                return outer.reply
        self.google=ModuleType('google'); self.genai=ModuleType('google.genai')
        self.genai.Client=Client
        self.genai.types=NS(HttpOptions=NS,HttpRetryOptions=NS,GenerateContentConfig=NS,
                            AutomaticFunctionCallingConfig=NS,Part=NS(from_bytes=lambda **kwargs:NS(**kwargs)))
        self.google.genai=self.genai

    def install(self):
        return patch.dict(sys.modules,{'google':self.google,'google.genai':self.genai})


class LiveTests(unittest.TestCase):
    def setUp(self):
        fixtures.VisualTests.setUp(self)
        self.addCleanup(patch.stopall)
        patch('socket.create_connection',side_effect=AssertionError('unexpected network')).start()
        patch('socket.socket.connect',side_effect=AssertionError('unexpected network')).start()
        patch.dict('os.environ',{'GEMINI_API_KEY':'FAKE_PHASE_3B_KEY'}).start()
        patch('logging.disable').start()

    def mock_request(self):
        return fixtures.VisualTests.request(self)

    def authorized_request(self):
        registered=self.mock_request()
        config=Config(mode=Mode.LIVE,model='gemini-2.5-flash',provider='gemini',limits=pilot_limits())
        auth=CloudAuthorization(self.source['document_id'],self.source['document_sha256'],
            'gemini',True,'BOUNDED_IMAGE_CROPS_ONLY',config.limits,pilot_id='synthetic-pilot',model=config.model,
            approved_crops={self.selection.manifest()['selection_id']:registered.manifest['crop_sha256']},
            owner_approved=True,free_tier_data_use_accepted=True,operator_confirmed=True)
        request=prepare_request(self.selection,self.pdf,self.tokens,self.root/'live-cache',config,auth,
                                RunBudget(RoutingPolicy()))
        return config,auth,request

    def sample(self, name='sample'):
        return register(self.pdf,self.root/name,workspace=self.root,project_id='synthetic',page=1,
            bbox=[10,10,90,60],task='NOTE',reason='Synthetic note',local_source_approved=True,reference='12 in')

    def transport(self,sdk,config,auth,request):
        with sdk.install():
            return LiveGeminiAdapter(str(self.pdf),config,auth).interpret(request,attempt=0,limits=config.limits)

    def live_execute(self, config, auth, sdk, name='live', **kwargs):
        import src.structural.visual.run_visual as runner
        real=runner.bounded_call
        def invoke(factory,method,args,values,budget):
            if isinstance(factory,LiveFactory):
                with sdk.install():
                    return getattr(factory(),method)(*args,**values),{}
            return real(factory,method,args,values,budget)
        with patch.object(runner,'bounded_call',side_effect=invoke):
            return execute([self.selection],self.root/name,pdf=self.pdf,tokens=self.tokens,config=config,
                authorization=auth,pilot_directory=self.root/'pilots',**kwargs)

    def test_supported_sdk_shape_one_image_no_hidden_retries_or_continuation(self):
        config,auth,request=self.authorized_request(); sdk=FakeSDK()
        result=self.transport(sdk,config,auth,request)
        self.assertEqual(len(sdk.calls),1); self.assertEqual(len(sdk.calls[0]['contents']),2)
        options=sdk.options[0]['http_options']
        self.assertEqual(options.retry_options.attempts,1)
        self.assertFalse(options.client_args['trust_env']); self.assertFalse(options.client_args['follow_redirects'])
        generation=sdk.calls[0]['config']; self.assertFalse(hasattr(generation,'continuation_token'))
        self.assertEqual(generation.response_mime_type,'application/json')
        self.assertEqual(generation.max_output_tokens,config.limits.output_tokens)
        self.assertEqual(result['usage']['input_tokens'],42)
        self.assertIsNone(result['monetary_cost'])

    def test_default_disabled_never_reads_credentials_or_source(self):
        with patch('src.structural.visual.samples.load_sample',side_effect=AssertionError('source')):
            self.assertEqual(run_sample('absent',self.root/'out')['status'],'DISABLED')
        with patch('src.structural.visual.run_sample.load_key',side_effect=AssertionError('key')):
            self.assertEqual(main(['run','--sample','absent','--output',str(self.root/'out')]),0)

    def test_missing_key_no_client(self):
        config,auth,request=self.authorized_request(); sdk=FakeSDK()
        with patch.dict('os.environ',{},clear=True):
            with self.assertRaisesRegex(ProviderFailure,'AUTHENTICATION'):
                self.transport(sdk,config,auth,request)
        self.assertEqual(sdk.options,[])

    def test_missing_optional_sdk_safe(self):
        config,auth,request=self.authorized_request()
        with patch.dict(sys.modules,{'google':None,'google.genai':None}):
            with self.assertRaisesRegex(ProviderFailure,'DEPENDENCY_UNAVAILABLE'):
                LiveGeminiAdapter(str(self.pdf),config,auth).interpret(request,attempt=0,limits=config.limits)

    def test_http_mock_response_adaptation_no_sockets(self):
        import httpx
        config,auth,request=self.authorized_request()
        def handle(req):
            self.assertEqual(req.method,'POST')
            return httpx.Response(200,json={'observations':[fixtures.observation(text='12 in')]})
        with httpx.Client(transport=httpx.MockTransport(handle),trust_env=False) as client:
            payload=client.post('https://synthetic.invalid/mock',json={'task':'NOTE'}).text
        adapted=self.transport(FakeSDK(response(payload)),config,auth,request)
        result=validated_result(self.selection,request,adapted['raw'],config.limits)
        self.assertEqual(result['proposals'][0]['status'],'REVIEW_REQUIRED')

    def test_structured_400_auth_and_429_rate_quota_classification(self):
        error=RuntimeError('never export'); error.code=400
        error.details={'error':{'details':[{'reason':'API_KEY_INVALID'}]}}
        self.assertEqual(error_code(error),'AUTHENTICATION')
        error.code=429; error.status='RESOURCE_EXHAUSTED'
        for quota,expected in [('RequestsPerMinute','RATE_LIMIT'),('RequestsPerDay','QUOTA')]:
            error.details={'error':{'details':[{'violations':[{'quotaId':quota}]}]}}
            self.assertEqual(error_code(error),expected)

    def test_expanded_live_budget_or_retries_not_authorized(self):
        config,auth,request=self.authorized_request()
        self.assertFalse(replace(auth,limits=replace(auth.limits,per_run=4)).permits_selection(self.selection,config))
        self.assertFalse(replace(auth,limits=replace(auth.limits,retries=1)).permits_selection(self.selection,config))

    def test_live_requires_locked_persistent_pilot_state(self):
        config,auth,_=self.authorized_request()
        with self.assertRaises(ValueError):
            execute([self.selection],self.root/'out',pdf=self.pdf,tokens=self.tokens,config=config,authorization=auth)
        from src.structural.visual.pilots import pilot_store
        with pilot_store(self.root/'pilots',config,auth):
            with self.assertRaises(BlockingIOError):
                with pilot_store(self.root/'pilots',config,auth): pass

    def test_no_owner_operator_free_tier_or_exact_model_approval(self):
        config,auth,request=self.authorized_request()
        for value in (replace(auth,owner_approved=False),replace(auth,operator_confirmed=False),
                      replace(auth,free_tier_data_use_accepted=False),replace(auth,model='different'),
                      replace(auth,document_sha256='a'*64),replace(auth,approved_crops={}),
                      replace(auth,approved_crops={self.selection.manifest()['selection_id']:'a'*64})):
            sdk=FakeSDK()
            with self.assertRaisesRegex(ProviderFailure,'NOT_AUTHORIZED'):
                self.transport(sdk,config,value,request)
            self.assertEqual(sdk.options,[])

    def test_changed_source_or_crop_rejected_before_client(self):
        config,auth,request=self.authorized_request(); sdk=FakeSDK()
        Path(request.image_path).write_bytes(b'corrupt')
        with self.assertRaises(ValueError): self.transport(sdk,config,auth,request)
        self.assertEqual(sdk.options,[])

    def test_task_specific_prompts_exclude_private_paths_reference_and_ocr_by_default(self):
        request=self.mock_request()
        texts=[]
        for task in ('OCR_DISAGREEMENT','NOTE','TABLE','ANNOTATION'):
            data=copy.deepcopy(request.manifest); data['selection']['task']=task
            texts.append(prompt(replace(request,manifest=data)))
        self.assertEqual(len(set(texts)),4)
        self.assertTrue(all(self.source['source_path'] not in text for text in texts))
        self.assertNotIn('ocr-synthetic',texts[0])
        self.assertIn('ocr-synthetic',prompt(request,True))

    def test_error_codes_sanitized_and_no_sdk_exception_text_persisted(self):
        config,auth,request=self.authorized_request()
        for status,expected in [(401,'AUTHENTICATION'),(403,'AUTHENTICATION'),(404,'MODEL_UNAVAILABLE'),
                                (429,'QUOTA'),(500,'PROVIDER_UNAVAILABLE')]:
            error=RuntimeError('FAKE_PHASE_3B_KEY private response'); error.code=status; error.status='RESOURCE_EXHAUSTED'
            sdk=FakeSDK(error=error)
            with self.assertRaisesRegex(ProviderFailure,expected) as context:
                self.transport(sdk,config,auth,request)
            self.assertNotIn('FAKE_PHASE',str(context.exception))
        self.assertEqual(error_code(TimeoutError('secret')),'TIMEOUT')
        error=RuntimeError(); error.code=429; error.status='RATE_LIMITED'
        self.assertEqual(error_code(error),'RATE_LIMIT')

    def test_safety_truncation_multiple_candidates_and_empty_response_rejected(self):
        for value in (response(finish='SAFETY'),response(finish='MAX_TOKENS'),response(raw=''),
                      NS(candidates=[],prompt_feedback=None),NS(candidates=[1,2],prompt_feedback=None)):
            with self.assertRaises(ProviderFailure): adapt(value,pilot_limits())

    def test_excess_response_or_accidental_secret_echo_rejected(self):
        for raw in ('x'*20000,'FAKE_PHASE_3B_KEY'):
            with self.assertRaises(ProviderFailure): adapt(response(raw),pilot_limits())

    def test_invalid_provider_usage_rejected(self):
        with self.assertRaises(ProviderFailure):
            adapt(response(usage=NS(prompt_token_count=-1)),pilot_limits())

    def test_transport_response_is_independently_validated(self):
        config,auth,request=self.authorized_request()
        for raw in ('{broken','{"observations":[{"page":1}]}',canonical({'observations':[
            fixtures.observation(token_ids=['fabricated'])]}),canonical({'observations':[
            fixtures.observation(bbox_px=[-1,0,10,10])]}),canonical({'observations':[
            fixtures.observation(text='12 in',unit='psi')]})):
            adapted=self.transport(FakeSDK(response(raw)),config,auth,request)
            with self.assertRaises(ValueError):
                validated_result(self.selection,request,adapted['raw'],config.limits)

    def test_valid_live_fake_metadata_checkpoint_and_resume_no_repeat(self):
        config,auth,_=self.authorized_request(); raw=canonical({'observations':[fixtures.observation(text='4.5%')]})
        sdk=FakeSDK(response(raw)); self.live_execute(config,auth,sdk)
        self.assertEqual(len(sdk.calls),1)
        before=(self.root/'live'/FILES[1]).read_bytes()
        resumed=FakeSDK(error=AssertionError('repeat'))
        self.live_execute(config,auth,resumed,name='resumed',resume_from=self.root/'live')
        self.assertEqual(resumed.calls,[]); self.assertEqual(before,(self.root/'resumed'/FILES[1]).read_bytes())
        proposal=json.loads(before); self.assertEqual(proposal['status'],'REVIEW_REQUIRED')
        self.assertFalse(proposal['comparison_ready']); self.assertEqual(self.tokens[0]['text'],'12 in')
        metadata=json.loads((self.root/'resumed'/FILES[0]).read_text())['provider_metadata']
        self.assertEqual(metadata['usage']['output_tokens'],12)
        artifacts=''.join(p.read_text() for p in (self.root/'live').rglob('*.json'))
        self.assertNotIn('FAKE_PHASE_3B_KEY',artifacts)

    def test_pilot_admissions_survive_fresh_output(self):
        config,auth,_=self.authorized_request(); first=FakeSDK()
        self.live_execute(config,auth,first)
        second=FakeSDK(); self.live_execute(config,auth,second,name='new-output')
        self.assertEqual(len(first.calls),1); self.assertEqual(second.calls,[])
        self.assertIn('BUDGET_EXHAUSTED',(self.root/'new-output'/FILES[0]).read_text())

    def test_quota_stops_later_outputs_without_new_cloud_calls(self):
        config,auth,_=self.authorized_request(); error=RuntimeError('secret'); error.code=429; error.status='RESOURCE_EXHAUSTED'
        first=FakeSDK(error=error); self.live_execute(config,auth,first)
        second=FakeSDK(); self.live_execute(config,auth,second,name='quota-next')
        self.assertEqual(len(first.calls),1); self.assertEqual(second.calls,[])
        self.assertIn('PROVIDER_UNAVAILABLE_QUOTA',(self.root/'quota-next'/FILES[0]).read_text())

    def test_required_verification_defers_live_and_preserves_budget(self):
        config,auth,_=self.authorized_request(); sdk=FakeSDK()
        self.live_execute(config,auth,sdk,verification_ready=False)
        self.assertEqual(sdk.calls,[])
        self.assertIn('MANDATORY_VERIFICATION_INCOMPLETE',(self.root/'live'/FILES[0]).read_text())

    def test_standalone_explicit_diagnostic_can_run_without_claiming_verification(self):
        config,auth,_=self.authorized_request(); sdk=FakeSDK()
        self.live_execute(config,auth,sdk,verification_ready=False,standalone=True)
        self.assertEqual(len(sdk.calls),1)
        diagnostics=json.loads((self.root/'live'/FILES[2]).read_text())
        self.assertFalse(diagnostics['mandatory_ocr_verification_claimed'])
        self.assertTrue(diagnostics['standalone_diagnostic'])

    def test_changed_model_policy_sdk_and_corrupt_pilot_rejected(self):
        config,auth,_=self.authorized_request(); self.live_execute(config,auth,FakeSDK())
        with self.assertRaises(CheckpointError):
            self.live_execute(replace(config,limits=replace(config.limits,per_page=2)),auth,FakeSDK(),name='changed')
        pilot=next((self.root/'pilots').rglob('*.json')); pilot.write_text('corrupt')
        with self.assertRaises(CheckpointError): self.live_execute(config,auth,FakeSDK(),name='corrupt')

    def test_sample_registration_no_full_document_ocr_or_cloud(self):
        with patch('src.ocr.paddle_backend.PaddleOCRBackend',side_effect=AssertionError('OCR')):
            body=self.sample()
        self.assertEqual(body['cloud_authorization_status'],'NOT_AUTHORIZED')
        checked,_,_=load_sample(self.root/'sample/sample.json',workspace=self.root); self.assertEqual(body,checked)

    def test_sample_requires_local_approval_and_blocks_reserved(self):
        with self.assertRaises(ValueError):
            register(self.pdf,self.root/'none',workspace=self.root,project_id='test',page=1,bbox=[0,0,30,30],task='NOTE',reason='test')
        reserved=self.root/'test_data/private.pdf'
        with self.assertRaises(ValueError):
            register(reserved,self.root/'blocked',workspace=self.root,project_id='test',page=1,bbox=[0,0,30,30],task='NOTE',reason='test',local_source_approved=True)

    def test_sample_four_rotations_and_original_page_coordinates(self):
        for rotation in (0,90,180,270):
            path=self.root/f'rot-{rotation}.pdf'; doc=fitz.open(); p=doc.new_page(width=200,height=160)
            p.insert_text((20,30),'12 in'); p.set_rotation(rotation); doc.save(path); doc.close()
            output=self.root/f'sample-{rotation}'
            body=register(path,output,workspace=self.root,project_id='rotate',page=1,bbox=[0,0,80,50],
                          task='NOTE',reason='rotation',local_source_approved=True)
            _,selection,request=load_sample(output/'sample.json',workspace=self.root)
            self.assertEqual(selection.source['page_rotation_degrees'],rotation)
            from src.ocr.rendering import RenderMetadata
            transform=RenderMetadata.from_dict(request.render).transform
            point=(40.,30.)
            restored=transform.pixel_to_pdf_point(transform.pdf_to_pixel_point(point))
            self.assertAlmostEqual(restored[0],point[0]); self.assertAlmostEqual(restored[1],point[1])

    def test_sample_source_manifest_missing_artifacts_and_crop_tampering(self):
        body=self.sample(); path=self.root/'sample/sample.json'
        image=self.root/'sample'/body['image_path']; original=image.read_bytes(); image.write_bytes(b'changed')
        with self.assertRaises(ValueError): load_sample(path,workspace=self.root)
        image.write_bytes(original); value=json.loads(path.read_text()); value['selection']['source']['page_number']=2
        path.write_text(canonical(value))
        with self.assertRaises(ValueError): load_sample(path,workspace=self.root)

    def test_sample_mock_inspection_report_and_reference_not_sent(self):
        self.sample(); path=self.root/'sample/sample.json'; output=self.root/'demo'
        raw=canonical({'observations':[fixtures.observation(text='12 in',category='NOTE')]})
        run_sample(path,output,workspace=self.root,mode=Mode.MOCK,provider=MockProvider((raw,)))
        result=inspect_result(path,output,workspace=self.root); self.assertEqual(len(result['proposals']),1)
        self.assertEqual(result['source_correctness'],'NOT_VERIFIED'); self.assertEqual(result['confirmed_evidence_added'],0)
        report=sample_report(path,output,workspace=self.root); self.assertIn('REVIEW_REQUIRED',report); self.assertIn('Human reference',report)
        self.assertFalse(list(output.rglob('confirmed_evidence.jsonl')))
        self.assertEqual(main(['report','--sample',str(path),'--output',str(output),'--workspace',str(self.root)]),0)
        self.assertTrue((output/'sample_results.md').is_file())

    def test_cli_live_flag_or_local_manifest_never_authorizes_cloud(self):
        self.sample(); path=self.root/'sample/sample.json'
        with self.assertRaises(SystemExit):
            main(['run','--sample',str(path),'--output',str(self.root/'live'),'--mode','LIVE'])
        self.assertFalse((self.root/'live').exists())

    def test_durable_mock_sample_resume(self):
        self.sample(); path=self.root/'sample/sample.json'
        run_sample(path,self.root/'first',workspace=self.root,mode=Mode.MOCK)
        run_sample(path,self.root/'resumed',workspace=self.root,mode=Mode.MOCK,resume_from=self.root/'first')
        self.assertEqual((self.root/'first'/FILES[1]).read_bytes(),(self.root/'resumed'/FILES[1]).read_bytes())
        inspect_result(path,self.root/'resumed',workspace=self.root)

    def test_rehashed_standalone_png_cannot_replace_original_pdf_crop(self):
        body=self.sample(); path=self.root/'sample/sample.json'
        image=self.root/'sample'/body['image_path']
        pixmap=fitz.Pixmap(image); pixmap.clear_with(255); pixmap.save(image)
        request=body['request']; request['render']['image_sha256']=sha256_file(image)
        request['crop_sha256']=sha256_file(image)
        from src.structural.context_schema import identifier
        request['crop_id']=identifier('visual-crop-',request['render'])
        request.pop('request_id'); request['request_id']=identifier('visual-request-',request)
        body.pop('sample_sha256'); body['sample_sha256']=hashlib.sha256(canonical(body).encode()).hexdigest()
        path.write_text(canonical(body))
        with self.assertRaisesRegex(ValueError,'original PDF crop'):
            load_sample(path,workspace=self.root)

    def test_rehashed_sample_cannot_redirect_workspace_credentials_or_budget(self):
        body=self.sample(); path=self.root/'sample/sample.json'
        body['workspace']=str(self.root/'unrelated')
        body.pop('sample_sha256'); body['sample_sha256']=hashlib.sha256(canonical(body).encode()).hexdigest()
        path.write_text(canonical(body))
        with self.assertRaisesRegex(ValueError,'operator workspace'):
            load_sample(path,workspace=self.root)

    def test_interrupted_live_admission_is_not_reset_on_resume(self):
        config,auth,_=self.authorized_request()
        import src.structural.visual.run_visual as runner
        with patch.object(runner,'bounded_call',side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):
                execute([self.selection],self.root/'interrupted',pdf=self.pdf,tokens=self.tokens,
                    config=config,authorization=auth,pilot_directory=self.root/'pilots')
        sdk=FakeSDK()
        self.live_execute(config,auth,sdk,name='resumed-interruption',resume_from=self.root/'interrupted')
        self.assertEqual(sdk.calls,[])
        diagnostics=json.loads((self.root/'resumed-interruption'/FILES[2]).read_text())
        self.assertEqual(len(diagnostics['ledger']['attempts']),1)
        self.assertEqual(diagnostics['status_counts'],{'BUDGET_EXHAUSTED':1})

    def test_large_input_bound_no_client_request(self):
        config,auth,request=self.authorized_request()
        config=replace(config,limits=replace(config.limits,input_tokens=8))
        auth=replace(auth,limits=config.limits)
        # Binding checks reject any stale request before client initialization.
        with self.assertRaises(ValueError):
            self.transport(FakeSDK(),config,auth,request)

    def test_dotenv_loader_narrow_read_preserves_file_and_environment(self):
        env=self.root/'.env'; contents='OTHER_SECRET=hidden\nGEMINI_API_KEY="FAKE_FILE_KEY" # comment\n'
        env.write_text(contents)
        with patch.dict('os.environ',{},clear=True):
            self.assertTrue(load_key(self.root)); import os
            self.assertEqual(os.environ['GEMINI_API_KEY'],'FAKE_FILE_KEY')
            self.assertNotIn('OTHER_SECRET',os.environ)
        self.assertEqual(env.read_text(),contents)
        with patch.dict('os.environ',{'GEMINI_API_KEY':'FAKE_ENV_KEY'}):
            self.assertTrue(load_key(self.root)); self.assertEqual(os.environ['GEMINI_API_KEY'],'FAKE_ENV_KEY')

    def test_dotenv_missing_or_malformed_nonfatal(self):
        with patch.dict('os.environ',{},clear=True):
            self.assertFalse(load_key(self.root))
            (self.root/'.env').write_text('GEMINI_API_KEY="unterminated')
            self.assertFalse(load_key(self.root))


if __name__=='__main__':
    unittest.main()
