"""Explicit normalized Gemini contract; real SDK serialization over blocked sockets."""
import base64
import copy
from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx
import pymupdf as fitz
from tests.structural import test_visual_diagnostics as diagnostics
from tests.structural import test_visual_live as live
from tests.structural import test_visual_provider as fixtures
from src.ocr.checkpoints import CheckpointError
from src.ocr.rendering import RenderMetadata, sha256_file
from src.structural.router import RunBudget, RoutingPolicy
from src.structural.visual.contracts import Config, Mode, Selection, Authorization, ProviderFailure
from src.structural.visual.coordinates import COORDINATE_VERSION
from src.structural.visual.gemini import LiveGeminiAdapter, provider_response_schema, prompt
from src.structural.visual.normalized_coordinates import NORMALIZED_VERSION as V, normalized_to_pixels, normalized_contract, adapt_normalized, validate_records
from src.structural.visual.requests import prepare_request
from src.structural.visual.run_visual import validated_result, validated_metadata, validate_export, FILES
from src.structural.visual.validation import InvalidResponse, RESPONSE_SCHEMA, validate_response


def observation(box=None, **extra):
    result = fixtures.observation(**extra)
    result.pop('bbox_px')
    result['bbox_yxyx_1000'] = box if box is not None else [100, 200, 300, 400]
    return result


def raw(*observations, version=V):
    return json.dumps({'coordinate_contract': version, 'observations': list(observations)})


class NormalizedTests(unittest.TestCase):
    setUp = diagnostics.DiagnosticsTests.setUp
    mock_request = diagnostics.DiagnosticsTests.mock_request
    authorized_request = diagnostics.DiagnosticsTests.authorized_request
    sdk_request = diagnostics.DiagnosticsTests.sdk_request
    live_execute = diagnostics.DiagnosticsTests.live_execute

    def inputs(self):
        config, auth, _ = self.authorized_request()
        config = replace(config, model='gemini-3.5-flash-lite')
        auth = replace(auth, model=config.model, coordinate_contract_version=V)
        request = prepare_request(self.selection,self.pdf,self.tokens,self.root/'norm-request',config,auth,RunBudget(RoutingPolicy()))
        return config, auth, request

    def metadata(self):
        return {'usage': {'input_tokens': 40, 'output_tokens': 20, 'total_tokens': 60, 'thinking_tokens': None},
                'elapsed_seconds': .2, 'provider_status': 'RESPONSE_RECEIVED', 'monetary_cost': None,
                'http_status': 200, 'finish_reason': 'STOP', 'coordinate_contract_version': V}

    def test_384_201_conversion(self):
        self.assertEqual(normalized_to_pixels([100,200,300,400],384,201), [76.80000000000001,20.1,153.60000000000002,60.3])

    def test_multiple_sizes_and_aspect_ratios(self):
        for w,h in ((1,1),(120,800),(1024,256),(384,201)):
            self.assertEqual(normalized_to_pixels([0,0,1000,1000],w,h),[0,0,w,h])

    def test_fractional_values_not_rounded(self):
        self.assertEqual(normalized_to_pixels([1.5,2.5,900.5,800.5],1000,1000),[2.5,1.5,800.5,900.5])

    def test_hypothetical_historical_box_not_reinterpreted(self):
        # Pure arithmetic example, not proof of the old model's intended convention.
        self.assertEqual(normalized_to_pixels([296,296,648,424],384,201),[113.66399999999999,59.495999999999995,162.816,130.248])

    def test_negative_rejected(self):
        with self.assertRaises(InvalidResponse): normalized_to_pixels([-1,0,20,20],384,201)

    def test_over_1000_rejected(self):
        with self.assertRaises(InvalidResponse): normalized_to_pixels([0,0,1001,1000],384,201)

    def test_reversed_axes_rejected(self):
        for box in ([500,0,20,100],[0,500,100,20]):
            with self.assertRaises(InvalidResponse): normalized_to_pixels(box,384,201)

    def test_degenerate_rejected(self):
        for box in ([0,0,0,100],[0,20,100,20]):
            with self.assertRaises(InvalidResponse): normalized_to_pixels(box,384,201)

    def test_nonfinite_boolean_and_strings_rejected(self):
        for bad in (float('nan'),float('inf'),-float('inf'),True,'FAKE_PHASE_3B_KEY',10**1000):
            with self.assertRaises(InvalidResponse): normalized_to_pixels([0,0,bad,100],384,201)

    def test_wrong_lengths_rejected(self):
        for box in (None,[0,1,2],[0,1,2,3,4]):
            with self.assertRaises(InvalidResponse): normalized_to_pixels(box,384,201)

    def test_invalid_dimensions(self):
        for dims in ((0,100),(-1,10),(True,10),(1.2,100)):
            with self.assertRaises(ValueError): normalized_to_pixels([0,0,1000,1000],*dims)

    def test_schema_and_local_contract_unchanged(self):
        original=copy.deepcopy(RESPONSE_SCHEMA); schema=provider_response_schema(V)
        fields=schema['properties']['observations']['items']['properties']
        self.assertIn('bbox_yxyx_1000',fields);self.assertNotIn('bbox_px',fields)
        self.assertEqual(schema['properties']['coordinate_contract']['enum'],[V])
        self.assertEqual(RESPONSE_SCHEMA,original)
        self.assertIn('bbox_px',provider_response_schema()['properties']['observations']['items']['properties'])
        with self.assertRaises(ValueError):provider_response_schema('guess')

    def test_dynamic_prompt_not_conflicting_pixels(self):
        config,auth,request=self.inputs(); text=prompt(request,coordinate_version=V)
        self.assertIn(json.dumps(normalized_contract(request.render),sort_keys=True,separators=(',',':')),text)
        self.assertIn('[ymin,xmin,ymax,xmax]',text);self.assertNotIn('Every bbox_px',text)
        self.assertIn('never the PDF',text);self.assertIn('untrusted data',text)

    def test_version_and_field_mismatch_fail_closed(self):
        config,auth,request=self.inputs()
        for response in (raw(observation(),version=COORDINATE_VERSION),json.dumps({'observations':[observation()]}),
                         raw(fixtures.observation()),raw({**observation(),'bbox_px':[0,0,1,1]})):
            with self.assertRaises(InvalidResponse):validated_result(self.selection,request,response,config.limits,self.metadata())

    def test_order_is_declared_not_guessed(self):
        # All-range-valid XYXY numbers cannot be detected as wrong YXYX intent;
        # declared YXYX is interpreted literally, without guessing/swapping.
        self.assertEqual(normalized_to_pixels([10,20,30,40],100,200),[2,2,4,6])

    def test_canonical_validator_still_rejects_normalized_payload(self):
        config,auth,request=self.inputs()
        with self.assertRaises(InvalidResponse):validate_response(raw(observation()),request,config.limits)

    def test_strict_citations_quantities_conditions_and_text(self):
        config,auth,request=self.inputs()
        for obs in (observation(token_ids=['fabricated']),observation(unit='MPa'),
                    observation(conditions=['imagined condition']),observation(text='x'*2049)):
            with self.assertRaises(InvalidResponse) as caught:
                validated_result(self.selection,request,raw(obs),config.limits,self.metadata())
            self.assertEqual(caught.exception.provider_coordinates[0]['validation_status'],'REJECTED')

    def test_all_response_rejected_when_one_box_invalid(self):
        config,auth,request=self.inputs()
        with self.assertRaises(InvalidResponse) as caught:
            validated_result(self.selection,request,raw(observation(),observation([0,0,1001,1000])),config.limits,self.metadata())
        self.assertEqual(len(caught.exception.provider_coordinates),2)
        self.assertTrue(all(r['validation_status']=='REJECTED' for r in caught.exception.provider_coordinates))

    def test_safe_failure_no_private_text_or_key(self):
        config,auth,request=self.inputs()
        with self.assertRaises(InvalidResponse) as caught:
            adapt_normalized(raw(observation([0,0,'FAKE_PHASE_3B_KEY private text',100])),request,config.limits)
        text=json.dumps(caught.exception.provider_coordinates)
        self.assertNotIn('FAKE_PHASE',text);self.assertNotIn('private',text)
        self.assertIn('NON_NUMERIC',text)

    def test_metadata_provenance_and_tamper_rejection(self):
        config,auth,request=self.inputs()
        result=validated_result(self.selection,request,raw(observation()),config.limits,self.metadata())
        meta=result['provider_metadata']; record=meta['coordinate_records'][0]
        self.assertEqual(record['reported_bbox_yxyx_1000'],[100,200,300,400]);self.assertEqual(record['validation_status'],'PASSED')
        self.assertEqual(result['proposals'][0]['status'],'REVIEW_REQUIRED');self.assertFalse(result['engineering_verified'])
        self.assertEqual(meta['usage']['total_tokens'],60);self.assertEqual(meta['http_status'],200)
        tampered=copy.deepcopy(meta);tampered['coordinate_records'][0]['converted_bbox_px'][0]+=1
        with self.assertRaises(InvalidResponse):validated_metadata(tampered)
        tampered=copy.deepcopy(meta);tampered['coordinate_records'][0]['secret']='private'
        with self.assertRaises(InvalidResponse):validated_metadata(tampered)

    def test_actual_sdk_normalized_serialization_one_png_no_retries(self):
        from google import genai
        config,auth,request=self.inputs(); client=genai.Client; calls=[]
        def handle(req):
            calls.append(1);self.assertEqual(req.url.path,'/v1beta/models/gemini-3.5-flash-lite:generateContent')
            body=json.loads(req.content); gen=body['generationConfig']
            self.assertEqual(gen['responseJsonSchema'],provider_response_schema(V))
            self.assertEqual(gen['responseMimeType'],'application/json');self.assertEqual(gen['candidateCount'],1)
            self.assertNotIn('local crop pixels',json.dumps(body['systemInstruction']))
            images=[p['inlineData'] for c in body['contents'] for p in c['parts'] if 'inlineData' in p]
            self.assertEqual(len(images),1);self.assertEqual(base64.urlsafe_b64decode(images[0]['data']),Path(request.image_path).read_bytes())
            return httpx.Response(200,json={'candidates':[{'content':{'role':'model','parts':[{'text':raw(observation())}]},'finishReason':'STOP'}],
                'usageMetadata':{'promptTokenCount':40,'candidatesTokenCount':20,'totalTokenCount':60}})
        def factory(**kw):
            options=kw['http_options'];self.assertEqual(options.retry_options.attempts,1)
            self.assertEqual(options.timeout,30000)
            transport=httpx.Client(transport=httpx.MockTransport(handle),**options.client_args)
            kw['http_options']=options.model_copy(update={'httpx_client':transport});return client(**kw)
        with patch.object(genai,'Client',side_effect=factory):
            reply=LiveGeminiAdapter(str(self.pdf),config,auth,V).interpret(request,attempt=0,limits=config.limits)
        result=validated_result(self.selection,request,reply.pop('raw'),config.limits,reply)
        self.assertEqual(len(calls),1);self.assertEqual(len(result['proposals']),1)

    def test_contract_authorization_mismatch_before_client(self):
        config,auth,request=self.inputs()
        with patch('google.genai.Client') as client,self.assertRaises(ProviderFailure):
            LiveGeminiAdapter(str(self.pdf),config,auth).interpret(request,attempt=0,limits=config.limits)
        client.assert_not_called()
        self.assertFalse(replace(auth,coordinate_contract_version='guess').permits_selection(self.selection,config))

    def test_source_and_image_integrity(self):
        config,auth,request=self.inputs()
        Path(request.image_path).write_bytes(b'corrupt')
        with self.assertRaises(ProviderFailure) as caught:
            LiveGeminiAdapter(str(self.pdf),config,auth,V).interpret(request,attempt=0,limits=config.limits)
        self.assertEqual(caught.exception.code,'SOURCE_INVALID')

    def test_invalid_json_duplicates_and_nonfinite_json(self):
        config,auth,request=self.inputs()
        for response in ('broken',raw(observation([0,0,float('nan'),100])),
                         '{"coordinate_contract":"'+V+'","coordinate_contract":"'+V+'","observations":[]}'):
            with self.assertRaises(InvalidResponse):adapt_normalized(response,request,config.limits)

    def test_success_resume_deterministic_and_changed_contract_rejected(self):
        config,auth,request=self.inputs(); sdk=live.FakeSDK(live.response(raw(observation())))
        self.live_execute(config,auth,sdk,name='norm-first')
        output=self.root/'norm-first'
        validate_export(output,pdf=self.pdf,tokens=self.tokens,config=config,authorization=auth)
        resumed=live.FakeSDK(live.response(raw(observation())))
        self.live_execute(config,auth,resumed,name='norm-resumed',resume_from=output)
        self.assertEqual(len(sdk.calls),1);self.assertEqual(len(resumed.calls),0)
        self.assertEqual((output/FILES[1]).read_bytes(),(self.root/'norm-resumed'/FILES[1]).read_bytes())
        with self.assertRaises(CheckpointError):
            self.live_execute(config,replace(auth,coordinate_contract_version=COORDINATE_VERSION),live.FakeSDK(),name='bad-contract',resume_from=output)

    def test_failure_metadata_durable_whole_response_rejection(self):
        config,auth,request=self.inputs(); sdk=live.FakeSDK(live.response(raw(observation(),observation([0,0,1001,1000]))))
        self.live_execute(config,auth,sdk,name='norm-bad')
        result=json.loads((self.root/'norm-bad'/FILES[0]).read_text())
        self.assertEqual(result['status'],'PROVIDER_ERROR');self.assertEqual(result['provider_metadata']['coordinate_contract_version'],V)
        self.assertEqual(len(result['provider_metadata']['coordinate_records']),2)
        self.assertEqual((self.root/'norm-bad'/FILES[1]).read_text(),'')
        validate_export(self.root/'norm-bad',pdf=self.pdf,tokens=self.tokens,config=config,authorization=auth)

    def test_four_rotations_original_pdf_roundtrip(self):
        for rotation in (0,90,180,270):
            pdf=self.root/f'norm-{rotation}.pdf';doc=fitz.open();page=doc.new_page(width=200,height=160)
            page.set_rotation(rotation);w,h=page.rect.width,page.rect.height;doc.save(pdf);doc.close()
            source={**self.source,'document_sha256':sha256_file(pdf),'page_width_points':w,'page_height_points':h,'page_rotation_degrees':rotation}
            selection=Selection(source,(5,7,w-5,h-7),'rot'+str(rotation),'NOTE','synthetic')
            config=Config(mode=Mode.MOCK);auth=Authorization(source['document_id'],source['document_sha256'],'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',config.limits)
            request=prepare_request(selection,pdf,[],self.root/f'render-{rotation}',config,auth,RunBudget(RoutingPolicy()))
            result=validated_result(selection,request,raw(observation()),config.limits,self.metadata())
            proposal=result['proposals'][0];transform=RenderMetadata.from_dict(request.render).transform
            box=proposal['observation']['bbox_px']
            for actual,px in zip(proposal['polygon_pdf'],((box[0],box[1]),(box[2],box[1]),(box[2],box[3]),(box[0],box[3]))):
                self.assertEqual(actual,list(transform.pixel_to_pdf_point(px)))
                back=transform.pdf_to_pixel_point(actual)
                for a,b in zip(back,px):self.assertAlmostEqual(a,b)
            self.assertEqual(proposal['source']['page_rotation_degrees'],rotation)

    def test_source_bound_overlay_review_only_and_preserves_source(self):
        from src.structural.visual.samples import run_sample
        from src.structural.visual.providers import MockProvider
        from src.structural.visual.review_overlay import write_review_overlay
        live.LiveTests.sample(self)
        sample=self.root/'sample/sample.json'; output=self.root/'overlay-run'
        original=self.pdf.read_bytes()
        run_sample(sample,output,workspace=self.root,mode=Mode.MOCK,
                   provider=MockProvider((json.dumps({'observations':[fixtures.observation()]}),)))
        overlay=write_review_overlay(sample,output,self.root/'review.svg',workspace=self.root)
        self.assertIn('<rect',overlay.read_text());self.assertIn('human review only',overlay.read_text())
        self.assertEqual(overlay.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.pdf.read_bytes(),original);self.assertFalse(list(output.rglob('confirmed_evidence.jsonl')))
        with self.assertRaises(ValueError):write_review_overlay(sample,output,overlay,workspace=self.root)

    def test_overlay_rejects_tampered_source(self):
        from src.structural.visual.samples import run_sample
        from src.structural.visual.review_overlay import write_review_overlay
        live.LiveTests.sample(self);sample=self.root/'sample/sample.json';output=self.root/'overlay-run'
        run_sample(sample,output,workspace=self.root,mode=Mode.MOCK)
        self.pdf.write_bytes(b'changed source')
        with self.assertRaises(ValueError):write_review_overlay(sample,output,self.root/'review.svg',workspace=self.root)
        self.assertFalse((self.root/'review.svg').exists())

    def test_request_identity_changes_with_coordinate_contract(self):
        config,auth,request=self.inputs()
        old=prepare_request(self.selection,self.pdf,self.tokens,self.root/'pixel-request',config,
                            replace(auth,coordinate_contract_version=COORDINATE_VERSION),RunBudget(RoutingPolicy()))
        self.assertNotEqual(request.request_id,old.request_id)
        self.assertEqual(request.manifest['provider_coordinate_contract'],V)
        self.assertFalse(auth.permits_request(old,config))
