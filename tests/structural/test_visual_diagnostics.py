"""Real installed SDK and safe diagnostics, with fake credentials/blocked sockets."""
import base64
from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx
from tests.structural import test_visual_live as fixtures
from src.structural.visual.contracts import ProviderFailure
from src.structural.visual.failure_diagnostics import failure_diagnostic, validate_diagnostic
from src.structural.visual.gemini import LiveGeminiAdapter, provider_response_schema
from src.structural.visual.providers import SafeOfflineProvider
from src.structural.visual.requests import prepare_request
from src.structural.visual.run_visual import FILES, validate_export, validated_result
from src.structural.visual.validation import RESPONSE_SCHEMA, InvalidResponse, validate_response
from src.structural.router import RunBudget, RoutingPolicy, BudgetExceeded


class DiagnosticsTests(unittest.TestCase):
    setUp = fixtures.LiveTests.setUp
    mock_request = fixtures.LiveTests.mock_request
    authorized_request = fixtures.LiveTests.authorized_request
    transport = fixtures.LiveTests.transport
    live_execute = fixtures.LiveTests.live_execute

    def sdk_request(self):
        config, auth, _ = self.authorized_request()
        config = replace(config, model='gemini-3.5-flash-lite')
        auth = replace(auth, model=config.model)
        request = prepare_request(self.selection,self.pdf,self.tokens,self.root/'request35',config,auth,RunBudget(RoutingPolicy()))
        return config, auth, request

    def actual_sdk(self, config, auth, request, handler):
        try:
            from google import genai
        except ImportError:
            self.skipTest('Optional Google SDK is not installed')
        actual_client = genai.Client
        def client(**kwargs):
            options=kwargs['http_options']
            self.assertEqual(options.retry_options.attempts,1)
            self.assertEqual(options.timeout,30000)
            http = httpx.Client(transport=httpx.MockTransport(handler),**options.client_args)
            kwargs['http_options']=options.model_copy(update={'httpx_client':http})
            return actual_client(**kwargs)
        with patch.object(genai,'Client',side_effect=client):
            return LiveGeminiAdapter(str(self.pdf),config,auth).interpret(request,attempt=0,limits=config.limits)

    def test_provider_schema_documented_subset_and_local_schema_unchanged(self):
        schema=provider_response_schema()
        text=schema['properties']['observations']['items']['properties']['text']
        self.assertNotIn('maxLength',text)
        self.assertEqual(RESPONSE_SCHEMA['properties']['observations']['items']['properties']['text']['maxLength'],2048)
        self.assertEqual(set(schema['properties']['observations']['items']['properties']),set(fixtures.fixtures.observation()))
        self.assertNotIn('additionalProperties',schema)
        self.assertFalse(RESPONSE_SCHEMA['additionalProperties'])
        self.assertEqual(schema['properties']['observations']['items']['properties']['unit']['type'],['string','null'])
        # Caller mutation cannot mutate subsequent requests or the local contract.
        text['type']='number'
        self.assertEqual(provider_response_schema()['properties']['observations']['items']['properties']['text']['type'],'string')

    def test_installed_sdk_wire_serialization_and_success_adaptation(self):
        config,auth,request=self.sdk_request(); calls=[]
        raw=json.dumps({'observations':[fixtures.fixtures.observation(text='12 in')]})
        def handle(req):
            calls.append(req)
            self.assertEqual(req.method,'POST')
            self.assertEqual(req.url.path,'/v1beta/models/gemini-3.5-flash-lite:generateContent')
            self.assertEqual(req.headers['x-goog-api-key'],'FAKE_PHASE_3B_KEY')
            body=json.loads(req.content)
            images=[p['inlineData'] for c in body['contents'] for p in c['parts'] if 'inlineData' in p]
            self.assertEqual(len(images),1)
            self.assertEqual(images[0]['mime_type'],'image/png')
            self.assertEqual(base64.urlsafe_b64decode(images[0]['data']),Path(request.image_path).read_bytes())
            self.assertEqual(body['generationConfig']['responseJsonSchema'],provider_response_schema())
            self.assertEqual(body['generationConfig']['maxOutputTokens'],1024)
            self.assertNotIn('tools',body)
            return httpx.Response(200,json={'candidates':[{'content':{'role':'model','parts':[{'text':raw}]},'finishReason':'STOP'}],
                'usageMetadata':{'promptTokenCount':40,'candidatesTokenCount':20,'totalTokenCount':60}})
        reply=self.actual_sdk(config,auth,request,handle)
        self.assertEqual(len(calls),1)
        self.assertEqual(reply['usage']['total_tokens'],60)
        proposals=validate_response(reply['raw'],request,config.limits)
        self.assertEqual(proposals[0]['status'],'REVIEW_REQUIRED')

    def test_actual_sdk_http_errors_preserve_safe_status_no_retry_or_secret(self):
        config,auth,request=self.sdk_request()
        cases=[(400,'INVALID_ARGUMENT','INVALID_REQUEST'),(401,'UNAUTHENTICATED','AUTHENTICATION'),
               (403,'PERMISSION_DENIED','AUTHENTICATION'),(404,'NOT_FOUND','MODEL_UNAVAILABLE'),
               (429,'RESOURCE_EXHAUSTED','QUOTA'),(500,'INTERNAL','PROVIDER_UNAVAILABLE'),(503,'UNAVAILABLE','PROVIDER_UNAVAILABLE')]
        for status,category,expected in cases:
            calls=[]
            def handle(req):
                calls.append(1)
                return httpx.Response(status,json={'error':{'code':status,'status':category,
                    'message':'FAKE_PHASE_3B_KEY private image body https://secret.invalid/?key=secret'}})
            with self.subTest(status=status), self.assertRaises(ProviderFailure) as caught:
                self.actual_sdk(config,auth,request,handle)
            error=caught.exception
            self.assertEqual(error.code,expected)
            d=error.diagnostics
            self.assertEqual(d['http_status'],status);self.assertEqual(d['provider_status'],category)
            self.assertEqual(d['failure_stage'],'PROVIDER_CALL')
            self.assertTrue(d['request_transmitted']);self.assertTrue(d['response_received'])
            self.assertFalse(d['retry_permitted']);self.assertEqual(len(calls),1)
            self.assertNotIn('FAKE_PHASE',json.dumps(d));self.assertNotIn('secret.invalid',json.dumps(d))
            self.assertNotIn('private',str(error))

    def test_rate_limit_and_invalid_key_structured_classification(self):
        config,auth,request=self.sdk_request()
        for status,detail,expected in [(400,{'reason':'API_KEY_INVALID'},'AUTHENTICATION'),
            (429,{'violations':[{'quotaId':'RequestsPerMinute'}]},'RATE_LIMIT'),
            (429,{'violations':[{'quotaId':'RequestsPerDay'}]},'QUOTA')]:
            def handle(req):
                return httpx.Response(status,json={'error':{'code':status,'status':'RESOURCE_EXHAUSTED',
                    'message':'private','details':[detail]}})
            with self.assertRaises(ProviderFailure) as caught:
                self.actual_sdk(config,auth,request,handle)
            self.assertEqual(caught.exception.code,expected)

    def test_timeout_transmission_unknown_and_no_retry(self):
        config,auth,request=self.sdk_request(); calls=[]
        def handle(req):
            calls.append(1);raise httpx.ReadTimeout('FAKE_PHASE_3B_KEY sensitive query',request=req)
        with self.assertRaises(ProviderFailure) as caught:
            self.actual_sdk(config,auth,request,handle)
        error=caught.exception
        self.assertEqual(error.code,'TIMEOUT');self.assertEqual(len(calls),1)
        self.assertTrue(error.diagnostics['timeout'])
        self.assertIsNone(error.diagnostics['request_transmitted'])
        self.assertEqual(error.diagnostics['exception_category'],'ReadTimeout')

    def test_actual_sdk_invalid_response_json_marks_received_response(self):
        config,auth,request=self.sdk_request()
        with self.assertRaises(ProviderFailure) as caught:
            self.actual_sdk(config,auth,request,lambda req:httpx.Response(200,text='not JSON'))
        self.assertEqual(caught.exception.code,'MALFORMED')
        self.assertEqual(caught.exception.diagnostics['http_status'],200)
        self.assertTrue(caught.exception.diagnostics['response_received'])

    def test_pretransmission_source_failure_diagnostic(self):
        config,auth,request=self.sdk_request()
        self.pdf.write_bytes(b'changed synthetic source')
        with self.assertRaises(ProviderFailure) as caught:
            LiveGeminiAdapter(str(self.pdf),config,auth).interpret(request,attempt=0,limits=config.limits)
        self.assertEqual(caught.exception.code,'SOURCE_INVALID')
        self.assertEqual(caught.exception.diagnostics['failure_stage'],'SOURCE_VALIDATION')
        self.assertFalse(caught.exception.diagnostics['request_transmitted'])

    def test_request_preparation_failure_never_initializes_client(self):
        config,auth,request=self.sdk_request()
        sdk=fixtures.FakeSDK()
        sdk.genai.types.GenerateContentConfig=lambda **kw: (_ for _ in ()).throw(ValueError('FAKE_PHASE_3B_KEY'))
        with self.assertRaises(ProviderFailure) as caught:
            self.transport(sdk,config,auth,request)
        self.assertEqual(caught.exception.code,'SDK_CONTRACT')
        self.assertEqual(caught.exception.diagnostics['failure_stage'],'REQUEST_PREPARATION')
        self.assertFalse(caught.exception.diagnostics['request_transmitted']);self.assertEqual(sdk.options,[])

    def test_response_adaptation_failure_stage(self):
        config,auth,request=self.sdk_request()
        with self.assertRaises(ProviderFailure) as caught:
            self.transport(fixtures.FakeSDK(fixtures.response(finish='MAX_TOKENS')),config,auth,request)
        self.assertEqual(caught.exception.code,'MALFORMED')
        self.assertEqual(caught.exception.diagnostics['failure_stage'],'RESPONSE_ADAPTATION')
        self.assertTrue(caught.exception.diagnostics['response_received'])

    def test_failure_metadata_survives_worker_checkpoint_export(self):
        config,auth,_=self.sdk_request()
        error=RuntimeError('FAKE_PHASE_3B_KEY private');error.code=400;error.status='INVALID_ARGUMENT'
        self.live_execute(config,auth,fixtures.FakeSDK(error=error),name='failed')
        output=self.root/'failed'
        decision=json.loads((output/FILES[0]).read_text())
        diag=decision['failure_diagnostics']
        self.assertEqual(diag['http_status'],400)
        self.assertRegex(diag['admission_id'],r'^visual-admission-[a-f0-9]{24}$')
        self.assertEqual(validate_export(output,pdf=self.pdf,tokens=self.tokens,config=config,authorization=auth)['confirmed_evidence_added'],0)
        self.assertNotIn('FAKE_PHASE_3B_KEY',(output/FILES[0]).read_text())

    def test_local_invalid_json_and_fabricated_citation_fail_closed(self):
        for index,raw in enumerate(('not JSON',json.dumps({'observations':[fixtures.fixtures.observation(token_ids=['fake-citation'])]}))):
            config,auth,_=self.sdk_request()
            auth=replace(auth,pilot_id='bad-response-'+str(index))
            self.live_execute(config,auth,fixtures.FakeSDK(fixtures.response(raw)),name='invalid'+str(index))
            decision=json.loads((self.root/('invalid'+str(index))/FILES[0]).read_text())
            diag=decision['failure_diagnostics']
            self.assertEqual(diag['failure_stage'],'LOCAL_VALIDATION')
            self.assertTrue(diag['response_received'])
            self.assertIn(diag['validation_category'],('INVALID_JSON','FABRICATED_OR_MISMATCHED_SOURCE_REFERENCE'))
            self.assertEqual((self.root/('invalid'+str(index))/FILES[1]).read_text(),'')

    def test_local_text_length_still_rejected_with_provider_subset(self):
        config,auth,request=self.sdk_request()
        raw=json.dumps({'observations':[fixtures.fixtures.observation(text='x'*2049)]})
        with self.assertRaisesRegex(InvalidResponse,'INVALID_TEXT'):
            validate_response(raw,request,config.limits)

    def test_diagnostics_reject_content_fields_status_and_secret(self):
        d=failure_diagnostic('gemini-3.5-flash-lite','PROVIDER_CALL')
        for unsafe in ({**d,'message':'secret'}, {**d,'provider_status':'FAKE_PHASE_3B_KEY'},
                       {**d,'model':'fake-phase-3b-key'}, {**d,'request_id':'secret-url'},
                       {**d,'retry_permitted':True}):
            if unsafe.get('model')=='fake-phase-3b-key':
                with patch.dict('os.environ',{'GEMINI_API_KEY':'fake-phase-3b-key'}),self.assertRaises(ValueError):
                    validate_diagnostic(unsafe)
            else:
                with self.assertRaises(ValueError):validate_diagnostic(unsafe)
        self.assertNotIn('details',SafeOfflineProvider(fixtures.FakeSDK()).__dict__)

    def test_memory_limit_not_reported_as_timeout(self):
        d=failure_diagnostic('gemini-3.5-flash-lite','WORKER_LIMIT',error=BudgetExceeded('MEMORY_BUDGET_EXHAUSTED'))
        self.assertFalse(d['timeout']);self.assertIsNone(d['request_transmitted'])


if __name__=='__main__':unittest.main()
