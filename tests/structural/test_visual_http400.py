"""Offline installed-SDK request and strictly allowlisted Google RPC diagnostics."""
import base64
import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import httpx
from tests.structural import test_visual_diagnostics as fixtures
from tests.structural import test_visual_provider as observations
from src.structural.visual.contracts import ProviderFailure
from src.structural.visual.failure_diagnostics import failure_diagnostic, validate_diagnostic
from src.structural.visual.gemini import provider_response_schema, prompt
from src.structural.visual.providers import SYSTEM_INSTRUCTION
from src.structural.visual.validation import RESPONSE_SCHEMA, InvalidResponse, validate_response


class HTTP400Tests(unittest.TestCase):
    setUp = fixtures.DiagnosticsTests.setUp
    mock_request = fixtures.DiagnosticsTests.mock_request
    authorized_request = fixtures.DiagnosticsTests.authorized_request
    sdk_request = fixtures.DiagnosticsTests.sdk_request
    actual_sdk = fixtures.DiagnosticsTests.actual_sdk

    def test_exact_sdk_request_minimal_schema_and_image(self):
        config,auth,request=self.sdk_request(); calls=[]
        def handler(req):
            calls.append(1)
            self.assertEqual(str(req.url),'https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent')
            self.assertEqual(req.method,'POST')
            encoded=base64.urlsafe_b64encode(Path(request.image_path).read_bytes()).decode()
            expected={'contents':[{'role':'user','parts':[{'text':prompt(request)},
                      {'inlineData':{'data':encoded,'mime_type':'image/png'}}]}],
                      'systemInstruction':{'parts':[{'text':SYSTEM_INSTRUCTION}],'role':'user'},
                      'generationConfig':{'responseMimeType':'application/json',
                        'responseJsonSchema':provider_response_schema(),'maxOutputTokens':1024,'candidateCount':1}}
            self.assertEqual(json.loads(req.content),expected)
            return httpx.Response(200,json={'candidates':[{'content':{'role':'model','parts':[{'text':'{"observations":[]}'}]},'finishReason':'STOP'}]})
        reply=self.actual_sdk(config,auth,request,handler)
        self.assertEqual(len(calls),1)
        self.assertEqual(validate_response(reply['raw'],request,config.limits),[])

    def test_minimal_schema_required_nullable_fields_and_strict_original(self):
        before=copy.deepcopy(RESPONSE_SCHEMA)
        schema=provider_response_schema()
        forbidden={'additionalProperties','minItems','maxItems','maxLength'}
        def visit(node):
            if isinstance(node,dict):
                self.assertFalse(forbidden & set(node))
                for value in node.values():visit(value)
            elif isinstance(node,list):
                for value in node:visit(value)
        visit(schema)
        item=schema['properties']['observations']['items']
        self.assertEqual(set(item['required']),set(item['properties']))
        self.assertEqual(item['properties']['quantity']['type'],['string','null'])
        self.assertEqual(item['properties']['unit']['type'],['string','null'])
        self.assertEqual(RESPONSE_SCHEMA,before)
        self.assertFalse(RESPONSE_SCHEMA['additionalProperties'])
        self.assertEqual(RESPONSE_SCHEMA['properties']['observations']['maxItems'],32)

    def simulated_error(self, details=None, message='private key FAKE_PHASE_3B_KEY'):
        config,auth,request=self.sdk_request();calls=[]
        def handler(req):
            calls.append(1)
            payload={'code':400,'status':'INVALID_ARGUMENT','message':message}
            if details is not None:payload['details']=details
            return httpx.Response(400,json={'error':payload})
        with self.assertRaises(ProviderFailure) as caught:
            self.actual_sdk(config,auth,request,handler)
        self.assertEqual(caught.exception.code,'INVALID_REQUEST')
        self.assertEqual(len(calls),1)
        return caught.exception.diagnostics

    def test_actual_sdk_bad_request_allowlisted_field_and_reason(self):
        d=self.simulated_error([{'@type':'type.googleapis.com/google.rpc.BadRequest','fieldViolations':[
            {'field':'generation_config.response_json_schema.properties.observations.items.properties.bbox_px.max_items',
             'reason':'INVALID_VALUE','description':'FAKE_PHASE_3B_KEY secret drawing'},
            {'field':'contents[0].parts[1].inline_data.mime_type','reason':'INVALID_FORMAT'}]}])
        self.assertEqual(d['field_violation_state'],'PRESENT_ALLOWLISTED')
        self.assertEqual(d['field_violations'],[
            {'field':'generationConfig.responseJsonSchema.properties.observations.items.properties.bbox_px.maxItems',
             'category':'FIELD_VIOLATION','reason':'INVALID_VALUE'},
            {'field':'contents.parts.inlineData.mimeType','category':'FIELD_VIOLATION','reason':'INVALID_FORMAT'}])
        self.assertNotIn('FAKE_PHASE',json.dumps(d));self.assertNotIn('drawing',json.dumps(d))

    def test_actual_sdk_no_structured_violation_never_guesses_field_from_message(self):
        d=self.simulated_error(message='maxOutputTokens invalid FAKE_PHASE_3B_KEY secret')
        self.assertEqual(d['field_violation_state'],'NOT_PROVIDED')
        self.assertEqual(d['field_violations'],[])
        self.assertEqual(d['http_status'],400)

    def test_unknown_paths_and_free_text_reasons_are_not_persisted(self):
        d=self.simulated_error([{'@type':'type.googleapis.com/google.rpc.BadRequest','fieldViolations':[
            {'field':'generationConfig.secret_project_name','reason':'INVALID_VALUE'},
            {'field':'https://private.invalid/?key=FAKE_PHASE_3B_KEY','description':'secret'}]}])
        self.assertEqual(d['field_violation_state'],'PRESENT_UNRECOGNIZED')
        self.assertEqual(d['field_violations'],[])
        d=self.simulated_error([{'@type':'type.googleapis.com/google.rpc.BadRequest','fieldViolations':[
            {'field':'generationConfig.responseJsonSchema','reason':'FAKE_PHASE_3B_KEY private detail'}]}])
        self.assertIsNone(d['field_violations'][0]['reason'])
        self.assertNotIn('private',json.dumps(d))

    def test_malformed_or_untyped_field_violations_not_trusted(self):
        for detail in ({'fieldViolations':[{'field':'model'}]},
                       {'@type':'type.googleapis.com/google.rpc.BadRequest','fieldViolations':'secret'},
                       {'@type':'unexpected-type','fieldViolations':[{'field':'model'}]}):
            d=failure_diagnostic('gemini-3.5-flash-lite','PROVIDER_CALL',error=SimpleNamespace(details={'error':{'details':[detail]}}))
            self.assertEqual(d['field_violation_state'],'NOT_PROVIDED')
            self.assertEqual(d['field_violations'],[])

    def test_nested_diagnostic_redaction_validator_rejects_content(self):
        d=failure_diagnostic('gemini-3.5-flash-lite','PROVIDER_CALL')
        invalid=[{**d,'field_violation_state':'PRESENT_ALLOWLISTED','field_violations':[
                  {'field':'model','category':'FIELD_VIOLATION','reason':None,'description':'secret'}]},
                 {**d,'field_violation_state':'PRESENT_ALLOWLISTED','field_violations':[
                  {'field':'model.secret','category':'FIELD_VIOLATION','reason':None}]},
                 {**d,'field_violation_state':'PRESENT_ALLOWLISTED','field_violations':[
                  {'field':'model','category':'FIELD_VIOLATION','reason':'FAKE_PHASE_3B_KEY'}]}]
        for value in invalid:
            with self.assertRaises(ValueError):validate_diagnostic(value)

    def test_historical_diagnostic_shape_remains_readable(self):
        d=failure_diagnostic('gemini-3.5-flash-lite','PROVIDER_CALL')
        d.pop('field_violations');d.pop('field_violation_state')
        self.assertEqual(validate_diagnostic(d),d)

    def test_relaxed_provider_constraints_are_strictly_rejected_locally(self):
        config,auth,request=self.sdk_request()
        obs=observations.observation()
        cases=[({'observations':[obs],'extra':'data'},'INVALID_SCHEMA'),
               ({'observations':[{**obs,'extra':'data'}]},'INVALID_SCHEMA_OR_FABRICATED_IDENTITY'),
               ({'observations':[{**obs,'bbox_px':[1,2,3]}]},'INVALID_COORDINATES'),
               ({'observations':[{**obs,'text':'x'*2049}]},'INVALID_TEXT'),
               ({'observations':[obs]*33},'OBSERVATION_LIMIT')]
        for value,code in cases:
            with self.subTest(code=code),self.assertRaisesRegex(InvalidResponse,code):
                validate_response(json.dumps(value),request,config.limits)


if __name__=='__main__':unittest.main()
