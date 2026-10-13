"""Pixel contract, strict rejection and private-content-free failure persistence."""
import copy
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import httpx
import pymupdf as fitz
from tests.structural import test_visual_diagnostics as diagnostics
from tests.structural import test_visual_live as live
from tests.structural import test_visual_provider as fixtures
from src.ocr.checkpoints import CheckpointError, Checkpoints
from src.ocr.rendering import RenderMetadata, sha256_file
from src.structural.router import RunBudget, RoutingPolicy
from src.structural.visual.contracts import Config, Mode, Limits, Selection, Authorization
from src.structural.visual.coordinates import COORDINATE_VERSION, coordinate_contract, coordinate_failure, validate_coordinate_failure
from src.structural.visual.failure_diagnostics import failure_diagnostic, validate_diagnostic
from src.structural.visual.gemini import prompt, TRANSPORT_VERSION
from src.structural.visual.requests import prepare_request
from src.structural.visual.run_visual import FILES, validate_export, validated_metadata, validated_result
from src.structural.visual.validation import InvalidResponse, validate_response


class CoordinateTests(unittest.TestCase):
    setUp = diagnostics.DiagnosticsTests.setUp
    mock_request = diagnostics.DiagnosticsTests.mock_request
    authorized_request = diagnostics.DiagnosticsTests.authorized_request
    sdk_request = diagnostics.DiagnosticsTests.sdk_request
    actual_sdk = diagnostics.DiagnosticsTests.actual_sdk
    live_execute = diagnostics.DiagnosticsTests.live_execute

    def rejected(self, box, code='OUT_OF_CROP', text='synthetic private note'):
        config,auth,request=self.sdk_request()
        observation=fixtures.observation(text=text,bbox_px=box)
        original=copy.deepcopy(observation)
        with self.assertRaisesRegex(InvalidResponse,code) as caught:
            validate_response(json.dumps({'observations':[observation]}),request,config.limits)
        self.assertEqual(observation,original)
        return caught.exception.coordinate_failure, request

    def test_valid_absolute_xyxy_pixels_and_subpixel_values(self):
        config,auth,request=self.sdk_request()
        for box in ([1,2,100,50],[0.1,0.2,0.8,0.9],[0,0,request.render['pixel_width'],request.render['pixel_height']]):
            p=validate_response(json.dumps({'observations':[fixtures.observation(bbox_px=box)]}),request,config.limits)[0]
            self.assertEqual(p['observation']['bbox_px'],box)
            self.assertEqual(p['status'],'REVIEW_REQUIRED')
            transform=RenderMetadata.from_dict(request.render).transform
            self.assertEqual(p['polygon_pdf'][0],list(transform.pixel_to_pdf_point((box[0],box[1]))))

    def test_normalized_1000_is_not_detected_or_converted(self):
        d,request=self.rejected([0,0,1000,1000])
        self.assertEqual(d['reported_bbox_px'],[0,0,1000,1000])
        self.assertFalse(d['normalization_attempted'])
        self.assertEqual(d['expected_units'],'ABSOLUTE_PNG_PIXELS')

    def test_normalized_or_pdf_coordinate_declaration_rejected(self):
        config,auth,request=self.sdk_request()
        for declaration in ('NORMALIZED_0_1','NORMALIZED_0_1000','PDF_PAGE_POINTS','YXYX','XYWH'):
            with self.assertRaisesRegex(InvalidResponse,'INVALID_SCHEMA_OR_FABRICATED_IDENTITY'):
                validate_response(json.dumps({'observations':[fixtures.observation(coordinate_system=declaration)]}),request,config.limits)

    def test_reversed_x(self):
        d,_=self.rejected([100,20,30,90]);self.assertEqual(d['rejection'],'REVERSED_OR_DEGENERATE')

    def test_reversed_y(self):
        d,_=self.rejected([10,90,100,20]);self.assertEqual(d['rejection'],'REVERSED_OR_DEGENERATE')

    def test_zero_width(self):
        self.rejected([10,20,10,40])

    def test_zero_height(self):
        self.rejected([10,20,40,20])

    def test_negative_coordinates(self):
        d,_=self.rejected([-1,0,100,40]);self.assertEqual(d['reported_bbox_px'][0],-1)

    def test_exceeding_raster_no_clamp(self):
        config,auth,request=self.sdk_request()
        box=[0,0,request.render['pixel_width']+1,40]
        d,_=self.rejected(box);self.assertEqual(d['reported_bbox_px'],box)

    def test_wrong_order_with_out_of_bounds_axis_not_swapped(self):
        d,_=self.rejected([10,30,80,1000]);self.assertEqual(d['reported_bbox_px'],[10,30,80,1000])

    def test_nan_infinity_fail_json_before_observation_acceptance(self):
        config,auth,request=self.sdk_request()
        for value in (float('nan'),float('inf'),-float('inf')):
            with self.assertRaisesRegex(InvalidResponse,'NONFINITE_JSON'):
                validate_response(json.dumps({'observations':[fixtures.observation(bbox_px=[0,0,value,20])]}),request,config.limits)
        with self.assertRaisesRegex(InvalidResponse,'INVALID_COORDINATES') as caught:
            validate_response('{"observations":['+json.dumps(fixtures.observation()).replace('140','1e309')+']}',request,config.limits)
        self.assertIn('NONFINITE',caught.exception.coordinate_failure['reported_bbox_px'])

    def test_missing_box_and_malformed_length(self):
        config,auth,request=self.sdk_request();obs=fixtures.observation();obs.pop('bbox_px')
        with self.assertRaisesRegex(InvalidResponse,'INVALID_SCHEMA_OR_FABRICATED_IDENTITY') as caught:
            validate_response(json.dumps({'observations':[obs]}),request,config.limits)
        self.assertEqual(caught.exception.coordinate_failure['reported_bbox_px'],[])
        d,_=self.rejected([1,2,3],code='INVALID_COORDINATES');self.assertEqual(d['rejection'],'INVALID_BOX_LENGTH')

    def test_bbox_strings_and_secrets_are_never_preserved(self):
        d,_=self.rejected([1,2,'FAKE_PHASE_3B_KEY private image text',30],code='INVALID_COORDINATES')
        self.assertNotIn('FAKE_PHASE',json.dumps(d));self.assertNotIn('private',json.dumps(d))
        self.assertIn('NON_NUMERIC',d['reported_bbox_px'])

    def test_machine_contract_dynamic_dimensions_no_fixed_sample_size(self):
        config,auth,request=self.sdk_request()
        c=coordinate_contract(request.render)
        self.assertEqual(c['width_px'],request.render['pixel_width'])
        self.assertEqual(c['height_px'],request.render['pixel_height'])
        self.assertEqual(c['order'],['x0','y0','x1','y1'])
        self.assertIn(json.dumps(c,sort_keys=True,separators=(',',':')),prompt(request))
        self.assertEqual(coordinate_contract({'pixel_width':123,'pixel_height':456})['y_rule'],'0 <= y0 < y1 <= 456')
        self.assertIn('not the PDF page',prompt(request));self.assertIn('XYWH',prompt(request))

    def test_all_rotations_crop_roundtrips_and_original_page_provenance(self):
        for rotation in (0,90,180,270):
            path=self.root/f'coords-{rotation}.pdf'
            doc=fitz.open();page=doc.new_page(width=200,height=160);page.set_rotation(rotation)
            width,height=page.rect.width,page.rect.height;doc.save(path);doc.close()
            source={**self.source,'document_sha256':sha256_file(path),'page_width_points':width,
                    'page_height_points':height,'page_rotation_degrees':rotation}
            selection=Selection(source,(4,4,80,50),'coordinate-region','NOTE','ROTATION_TEST')
            config=Config(mode=Mode.MOCK)
            auth=Authorization(source['document_id'],source['document_sha256'],'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',config.limits)
            request=prepare_request(selection,path,[],self.root/f'crop-{rotation}',config,auth,RunBudget(RoutingPolicy()))
            box=[5,10,request.render['pixel_width']-5,request.render['pixel_height']-10]
            p=validate_response(json.dumps({'observations':[fixtures.observation(bbox_px=box)]}),request,config.limits)[0]
            transform=RenderMetadata.from_dict(request.render).transform
            for original,page_point in zip(((box[0],box[1]),(box[2],box[1]),(box[2],box[3]),(box[0],box[3])),p['polygon_pdf']):
                restored=transform.pdf_to_pixel_point(page_point)
                for expected,actual in zip(original,restored):self.assertAlmostEqual(expected,actual,places=9)
            self.assertEqual(p['source']['coordinate_frame'],'ROTATED_PAGE_POINTS')
            self.assertEqual(p['source']['page_rotation_degrees'],rotation)

    def test_single_invalid_observation_rejects_entire_response_with_index(self):
        config,auth,_=self.sdk_request()
        raw=json.dumps({'observations':[fixtures.observation(),fixtures.observation(bbox_px=[0,0,1000,1000])]})
        self.live_execute(config,auth,live.FakeSDK(live.response(raw)),name='whole-response')
        output=self.root/'whole-response';d=json.loads((output/FILES[0]).read_text())
        self.assertEqual(d['status'],'PROVIDER_ERROR');self.assertEqual((output/FILES[1]).read_text(),'')
        self.assertEqual(d['failure_diagnostics']['coordinate_failure']['observation_index'],1)
        self.assertNotIn('raw',d)
        self.assertEqual(validate_export(output,pdf=self.pdf,tokens=self.tokens,config=config,authorization=auth)['confirmed_evidence_added'],0)

    def test_actual_sdk_http_usage_and_coordinate_failure_survive_export(self):
        config,auth,request=self.sdk_request();calls=[]
        raw=json.dumps({'observations':[fixtures.observation(text='unapproved private statement',bbox_px=[0,0,1000,1000])]})
        def handler(req):
            calls.append(1)
            return httpx.Response(200,json={'candidates':[{'content':{'role':'model','parts':[{'text':raw}]},'finishReason':'STOP'}],
                            'usageMetadata':{'promptTokenCount':10,'candidatesTokenCount':20,'totalTokenCount':30}})
        reply=self.actual_sdk(config,auth,request,handler)
        self.assertEqual(reply['http_status'],200);self.assertEqual(reply['finish_reason'],'STOP')
        import src.structural.visual.run_visual as runner
        real=runner.bounded_call
        def invoke(factory,method,args,values,budget):
            from src.structural.visual.gemini import LiveFactory
            if isinstance(factory,LiveFactory):return {'ok':True,'reply':reply},{}
            return real(factory,method,args,values,budget)
        with patch.object(runner,'bounded_call',side_effect=invoke):
            runner.execute([self.selection],self.root/'sdk-failure',pdf=self.pdf,tokens=self.tokens,config=config,
                           authorization=auth,pilot_directory=self.root/'pilots')
        output=self.root/'sdk-failure';d=json.loads((output/FILES[0]).read_text());f=d['failure_diagnostics']
        self.assertEqual(f['http_status'],200);self.assertTrue(f['response_received'])
        self.assertEqual(f['coordinate_failure']['reported_bbox_px'],[0,0,1000,1000])
        self.assertIsNotNone(f['local_validation_seconds'])
        self.assertEqual(d['provider_metadata']['usage']['total_tokens'],30)
        self.assertEqual(d['provider_metadata']['coordinate_contract_version'],COORDINATE_VERSION)
        self.assertNotIn('unapproved',(output/FILES[0]).read_text())
        self.assertNotIn('unapproved',''.join(p.read_text() for p in (output/'checkpoints').glob('*.json')))
        self.assertEqual(len(calls),1)
        self.assertEqual(validate_export(output,pdf=self.pdf,tokens=self.tokens,config=config,authorization=auth)['valid'],True)

    def test_unknown_http_status_is_not_claimed_as_200(self):
        config,auth,_=self.sdk_request()
        self.live_execute(config,auth,live.FakeSDK(live.response(json.dumps({'observations':[fixtures.observation(bbox_px=[0,0,999,999])]}))),name='unknown-status')
        d=json.loads((self.root/'unknown-status'/FILES[0]).read_text())
        self.assertIsNone(d['failure_diagnostics']['http_status']);self.assertIsNone(d['provider_metadata']['http_status'])
        self.assertEqual(d['provider_metadata']['finish_reason'],'STOP')

    def test_safe_metadata_validator_no_extra_private_fields_or_false_status(self):
        old={'usage':{'input_tokens':1,'output_tokens':2,'total_tokens':3,'thinking_tokens':None},
             'elapsed_seconds':1,'provider_status':'RESPONSE_RECEIVED','monetary_cost':None}
        self.assertEqual(validated_metadata(old),old)
        for metadata in ({**old,'message':'FAKE_PHASE_3B_KEY'},
                         {**old,'http_status':400,'finish_reason':'STOP','coordinate_contract_version':COORDINATE_VERSION},
                         {**old,'http_status':200,'finish_reason':'private response','coordinate_contract_version':COORDINATE_VERSION}):
            with self.assertRaises(InvalidResponse):validated_metadata(metadata)

    def test_coordinate_diagnostic_validator_rejects_extra_text_and_nonfinite(self):
        d,_=self.rejected([0,0,999,999])
        for bad in ({**d,'text':'private'}, {**d,'reported_bbox_px':[0,0,float('nan'),999]},
                    {**d,'reported_bbox_px':[0,0,'FAKE_PHASE_3B_KEY',999]}, {**d,'normalization_attempted':True}):
            with self.assertRaises(ValueError):validate_coordinate_failure(bad)
        f=failure_diagnostic('gemini-3.5-flash-lite','LOCAL_VALIDATION',coordinates=d,validation='OUT_OF_CROP')
        self.assertEqual(validate_diagnostic(f),f)

    def test_bounded_numeric_failure_diagnostics(self):
        d=coordinate_failure(0,[10**30,0,1,2]*4,{'pixel_width':123,'pixel_height':456},'INVALID_BOX_LENGTH')
        self.assertEqual(len(d['reported_bbox_px']),8);self.assertFalse(d['values_complete'])
        self.assertIn('NUMERIC_LIMIT',d['reported_bbox_px'])
        huge,_=self.rejected([0,0,10**400,40])
        self.assertIn('NUMERIC_LIMIT',huge['reported_bbox_px'])

    def test_authoritative_citations_remain_strict(self):
        config,auth,request=self.sdk_request()
        for refs in (['invented-token'],['unrelated-source-id']):
            with self.assertRaisesRegex(InvalidResponse,'FABRICATED_OR_MISMATCHED_SOURCE_REFERENCE'):
                validate_response(json.dumps({'observations':[fixtures.observation(token_ids=refs)]}),request,config.limits)

    def test_old_diagnostics_readable_and_changed_contract_checkpoint_incompatible(self):
        d=failure_diagnostic('gemini-3.5-flash-lite','PROVIDER_CALL')
        for key in ['coordinate_failure','local_validation_seconds','field_violation_state','field_violations']:d.pop(key)
        self.assertEqual(validate_diagnostic(d),d)
        config,auth,request=self.sdk_request()
        self.assertEqual(TRANSPORT_VERSION,'generate-content-3b-5')
        cp=Checkpoints(self.root/'old-coordinate-cp',{'coordinate_contract':'previous'})
        cp.save('result',{'response':'historical'},reusable=True)
        with self.assertRaises(CheckpointError):
            Checkpoints(self.root/'new-coordinate-cp',{'coordinate_contract':COORDINATE_VERSION},resume=self.root/'old-coordinate-cp').load('result')


if __name__=='__main__':unittest.main()
