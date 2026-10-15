"""Synthetic role/source-bound integration; no real provider or models in CI."""
from dataclasses import replace,asdict
from pathlib import Path
import copy,json,socket,tempfile,time,unittest
from unittest.mock import patch
import pymupdf as fitz
from fastapi.testclient import TestClient

from src.demo.contracts import load_json,save_json,seal,unseal,digest,DemoError
from src.demo_library.campaign import prepare
from src.demo_library.ranking import CurationConfig
from src.demo_pipeline.admission import CuratedRegistry
from src.demo_pipeline.contracts import Profile,AuthenticatedArtifacts,STAGES
from src.demo_pipeline.engine import execute_side
from src.demo_pipeline.readers import context,region
from src.demo_pipeline.api import create_app
from src.demo_pipeline.visual import register_entry,Consent,run_boundary,VisualService
from src.demo_pipeline.jobs import Jobs
from src.ocr.paddle_backend import PaddleOCRBackend
from src.ocr.rendering import RenderMetadata
from src.ocr.regions import RegionCrop
from src.ocr.secondary_backend import SecondaryRegionInput
from src.ingestion.document_pair import create_explicit_pair
from src.ocr.artifacts import native_tokens,token_record,candidates_from_tokens
from src.ocr.models import OCRPageContext
from src.comparison.build_comparison_inventory import build_inventory
from src.structural.visual.contracts import Config,Limits,Mode,Authorization
from src.structural.visual.providers import MockProvider
from src.structural.visual.normalized_coordinates import NORMALIZED_VERSION

TEXT='Allowable bearing pressure 1500 psf. Foundations shall be inspected before concrete placement. Minimum footing width 24 inches. The footing requirement remains subject to the stated source conditions.'


def fixture(root,rotation=0,*,raster=False):
    for role in ('structural','geotechnical'):
        doc=fitz.open();p=doc.new_page(width=600,height=700)
        p.insert_textbox(fitz.Rect(40,40,550,160),role.title()+' design note. '+TEXT,fontsize=11)
        p.set_rotation(rotation)
        if raster and role=='structural':
            rasterdoc=fitz.open();rp=rasterdoc.new_page(width=300,height=150)
            rp.insert_textbox(fitz.Rect(10,10,290,140),TEXT,fontsize=9)
            png=rp.get_pixmap().tobytes('png');rasterdoc.close()
            page=doc.new_page(width=300,height=150);page.insert_image(page.rect,stream=png)
        doc.save(root/(role+'.pdf'));doc.close()
    pair=create_explicit_pair(root/'geotechnical.pdf',root/'structural.pdf',project_id='synthetic',workspace=root).to_dict()
    run=root/'existing';(run/'separated_documents').mkdir(parents=True);(run/'comparisons').mkdir()
    save_json(run/'separated_documents/document_pair_manifest.json',pair)
    save_json(run/'pipeline_summary.json',{'pair':{r+'_document_id':pair[r]['document_id'] for r in ('structural','geotechnical')}})
    pages=[];cs=[]
    for role in ('structural','geotechnical'):
        source=pair[role]
        with fitz.open(root/(role+'.pdf')) as doc:
            p=doc[0];ctx=OCRPageContext(source['document_id'],source['document_name'],1,p.rect.width,p.rect.height,source['document_type'])
            fields={'project_id':'synthetic',**source,'page':1,'page_number':1,'coordinate_frame':'ROTATED_PAGE_POINTS','page_type':'GEOTECHNICAL' if role=='geotechnical' else 'STRUCTURAL','sheet':None}
            tokens=[token_record(t,fields) for t in native_tokens(p,ctx)];cs+=candidates_from_tokens(tokens,fields);pages.append(fields)
    (run/'evidence_candidates.jsonl').write_text(''.join(json.dumps(c)+'\n' for c in cs))
    (run/'comparisons/comparison_inventory.jsonl').write_text(''.join(json.dumps(c)+'\n' for c in build_inventory(pages,cs)))
    catalog={'synthetic':{'run':'existing','hashes':{r:pair[r]['document_sha256'] for r in ('structural','geotechnical')}}}
    visual=None
    if raster:
        from src.structural.visual.samples import register
        register(root/'structural.pdf',root/'registered',workspace=root,project_id='synthetic',page=2,bbox=[0,0,300,150],
            task='ANNOTATION',reason='SYNTHETIC_RASTER_SOURCE',local_source_approved=True,padding=0)
        visual=root/'registered/sample.json'
    prepare(root,root/'prepared',catalog=catalog,config=CurationConfig(),visual_path=visual)


class Predictor:
    def __init__(self,text):self.text=text;self.calls=0
    def predict(self,input):
        self.calls+=1
        pix=fitz.Pixmap(input);poly=[[8,8],[pix.width-8,8],[pix.width-8,pix.height-8],[8,pix.height-8]]
        return [{'rec_texts':[self.text],'rec_scores':[.999],'rec_polys':[poly],'dt_polys':[poly],'dt_scores':[.999],'textline_orientation_angles':[0]}]


class Runner:
    def __init__(self,*,fail=None,conflict=False):self.calls=[];self.fail=fail;self.conflict=conflict
    def __call__(self,name,side,image,primary):
        self.calls.append(name)
        if name==self.fail:raise RuntimeError('private text API key must never be exposed')
        render=RenderMetadata.from_dict(side['render']);ctx=context(side);reg=region(side)
        text=side['observation'].get('text',TEXT)
        if name=='PADDLE_OCR':
            result=PaddleOCRBackend(predictor=Predictor(text)).process_page(image,render,ctx)
            tokens=[replace(t,region_id=reg.region_id,region_type=reg.region_type.value,region_polygon_pdf=reg.polygon_pdf).to_dict() for t in result.tokens]
        else:
            crop=RegionCrop('crop-test',reg.region_id,render.render_id,image,render.image_sha256,0,0,render.pixel_width,render.pixel_height,False)
            request=SecondaryRegionInput(ctx,reg,crop,render);request.validate()
            text=text.replace('1500','1600') if self.conflict else text
            poly=((8,8),(render.pixel_width-8,8),(render.pixel_width-8,render.pixel_height-8),(8,render.pixel_height-8))
            tokens=[request.token(text=text,local_polygon=poly,confidence=.999,engine='ocr_doctr',engine_version='test-double',model_name='fake',model_version='fixture-v1',occurrence=0,detection_confidence=.999).to_dict()]
        return {'tokens':tokens,'status':'SUCCEEDED','warnings':[],'provenance':{'engine':'test-double'},'startup_seconds':0,'inference_seconds':0,'reader_calls':1}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        fixture(self.root);self.registry=CuratedRegistry(self.root/'prepared',self.root)
        self.path,self.m=self.registry.dataset('synthetic');self.store=AuthenticatedArtifacts(self.root/'artifacts')
        self.sample=next(s for s in self.m['samples'] if 'structural' in s['sides'])
        self.profile=Profile(diagnostic_ocr=True)
    def run_side(self,runner=None,role='structural',sample=None,output='run',profile=None):
        return execute_side(self.path,self.m,sample or self.sample,role,self.root,self.root/output,
            profile or self.profile,store=self.store,stage_runner=runner or Runner())

    def test_curated_admission_listing_preview(self):
        self.assertEqual(len(self.registry.samples),2)
        for sample_id in self.registry.samples:
            _,_,s=self.registry.sample(sample_id);role=next(iter(s['sides']));data,h=self.registry.preview(sample_id,role)
            self.assertTrue(data.startswith(b'\x89PNG'));self.assertEqual(len(h),64)

    def test_one_automatic_plan_no_model_flags(self):
        result=self.run_side();self.assertEqual({s['stage'] for s in result['stages']},set(STAGES))
        self.assertEqual(len(result['primary_observations']),1);self.assertEqual(len(result['secondary_observations']),1)
        self.assertEqual(next(s for s in result['stages'] if s['stage']=='GEMINI_VISUAL')['status'],'NOT_AUTHORIZED')
        self.assertTrue(result['diagnostic_ocr_only']);self.assertFalse(result['cloud_stage_complete'])
        self.assertTrue(all(t['source']=='NATIVE_PDF_TEXT' for t in result['tokens'] if t['token_id'] in result['authoritative_token_ids']))

    def test_default_native_routing_no_inference(self):
        runner=Runner();result=self.run_side(runner,profile=Profile())
        self.assertEqual(runner.calls,[]);self.assertEqual(result['fresh_reader_calls'],0)
        self.assertEqual(next(s for s in result['stages'] if s['stage']=='PADDLE_OCR')['status'],'SKIPPED_BY_ROUTING')

    def test_structural_semantic_v2(self):
        r=self.run_side();self.assertTrue(r['semantic_v2']);self.assertTrue(all(c['schema_version']==2 and c['evidence_status']!='FOUND' for c in r['semantic_v2']))

    def test_geotechnical_v1_not_structural_v2(self):
        s=next(s for s in self.m['samples'] if 'geotechnical' in s['sides']);r=self.run_side(role='geotechnical',sample=s)
        self.assertIsNone(r['semantic_v2']);self.assertTrue(r['evidence_v1']);self.assertTrue(all(e['role']=='geotechnical' for e in r['evidence_v1']))

    def test_agreement_uses_existing_policy(self):
        r=self.run_side();self.assertTrue(r['reader_comparisons']);self.assertTrue(all(c['review_action']=='KEEP_PRIMARY' for c in r['reader_comparisons']))
        self.assertFalse(r['engineering_verified']);self.assertFalse(r['comparison_ready'])

    def test_conflicting_readings_remain_separate(self):
        r=self.run_side(Runner(conflict=True));self.assertEqual(len(r['primary_observations']),1);self.assertEqual(len(r['secondary_observations']),1)
        self.assertTrue(any(c['review_action']!='KEEP_PRIMARY' for c in r['reader_comparisons']))
        self.assertNotEqual(r['primary_observations'][0]['text'],r['secondary_observations'][0]['text'])

    def test_secondary_failure_keeps_primary_and_abstention(self):
        r=self.run_side(Runner(fail='DOCTR_VERIFICATION'));self.assertEqual(r['status'],'PARTIAL');self.assertTrue(r['primary_observations'])
        self.assertTrue(all(c['review_action']=='ABSTAIN' for c in r['reader_comparisons']))
        self.assertNotIn('private text',json.dumps(r['stages']))

    def test_primary_failure_does_not_erase_native(self):
        r=self.run_side(Runner(fail='PADDLE_OCR'));self.assertEqual(r['status'],'PARTIAL');self.assertTrue(r['native_token_ids']);self.assertFalse(r['primary_observations'])

    def test_compatible_resume_reuses_both_readers(self):
        first=Runner();a=self.run_side(first);second=Runner();b=self.run_side(second)
        self.assertEqual(second.calls,[]);self.assertEqual(a['tokens'],b['tokens']);self.assertEqual(a['evidence_v1'],b['evidence_v1']);self.assertEqual(b['fresh_reader_calls'],0)

    def test_interrupted_verification_resumes_completed_primary(self):
        a=self.run_side(Runner(fail='DOCTR_VERIFICATION'));runner=Runner();b=self.run_side(runner)
        self.assertEqual(runner.calls,['DOCTR_VERIFICATION']);self.assertEqual(a['primary_observations'][0]['token_id'],b['primary_observations'][0]['token_id'])

    def test_cached_raw_observations_cannot_be_forged(self):
        self.run_side();p=self.root/'run/PADDLE_OCR.json';v=load_json(p);v['body']['tokens'][0]['text']='fabricated';save_json(p,v)
        with self.assertRaises(DemoError):self.run_side()

    def test_changed_profile_rejects_cached_inference(self):
        self.run_side()
        with self.assertRaises(ValueError):self.run_side(profile=replace(self.profile,stage_seconds=80))

    def test_changed_source_rejected(self):
        with (self.root/'structural.pdf').open('ab') as f:f.write(b'change')
        with self.assertRaises(DemoError):self.registry.sample(self.sample['sample_id'])

    def test_image_hash_rejected(self):
        side=self.sample['sides']['structural'];(self.path.parent/side['png_path']).write_bytes(b'bad')
        with self.assertRaises(DemoError):self.registry.preview(self.sample['sample_id'],'structural')

    def test_zero_network_diagnostic_ocr(self):
        with patch.object(socket.socket,'connect',side_effect=AssertionError('network')):r=self.run_side()
        self.assertEqual(r['cloud_requests'],0)

    def test_stage_progress_and_no_whole_pdf(self):
        states=[]
        r=execute_side(self.path,self.m,self.sample,'structural',self.root,self.root/'progress',self.profile,store=self.store,stage_runner=Runner(),journal=lambda s:states.append(copy.deepcopy(s)))
        self.assertTrue(any(s[-1]['status']=='RUNNING' for s in states));self.assertEqual(r['coverage'],'BOUNDED_REGISTERED_CROP_ONLY')

    def test_missing_model_assets_explicit_no_download(self):
        profile=replace(self.profile,paddle_cache='absent',doctr_cache='absent')
        r=execute_side(self.path,self.m,self.sample,'structural',self.root,self.root/'missing',profile,store=self.store)
        self.assertIn('PADDLE_MODEL_ASSETS_MISSING',[s['safe_reason_code'] for s in r['stages']]);self.assertEqual(r['status'],'PARTIAL')

    def test_budget_reserved_for_verification(self):
        runner=Runner();r=self.run_side(runner,profile=replace(self.profile,total_seconds=5))
        self.assertEqual(runner.calls,[]);self.assertEqual(r['status'],'PARTIAL')

    def test_private_artifact_key_permissions(self):
        key=self.root/'artifacts/artifact.key';self.assertEqual(key.stat().st_mode&0o777,0o600)
        self.store.write(self.root/'payload.json',{'tokens':[]});self.assertEqual(self.store.read(self.root/'payload.json'),{'tokens':[]})

    def test_authentic_interrupted_stage_commit_recovers_without_inference(self):
        self.run_side();folder=self.root/'run/checkpoints'
        for p in folder.glob('*.json'):p.unlink()
        runner=Runner();r=self.run_side(runner);self.assertEqual(runner.calls,[]);self.assertEqual(r['fresh_reader_calls'],0)

    def test_corrupt_checkpoint_rejected(self):
        self.run_side();p=next((self.root/'run/checkpoints').glob('*.json'));p.write_text('{}')
        with self.assertRaises(ValueError):self.run_side()

    def test_native_ids_and_text_preserved(self):
        r=self.run_side();side=self.sample['sides']['structural'];expected=side['context_observations']
        actual={t['token_id']:t for t in r['tokens'] if t['source']=='NATIVE_PDF_TEXT'}
        for t in expected:self.assertEqual(actual[t['token_id']]['text'],t['text']);self.assertEqual(actual[t['token_id']]['polygon_pdf'],t['polygon_pdf'])

    def test_model_memory_failure_is_explicit_partial(self):
        def exhausted(*a):raise RuntimeError('MEMORY_BUDGET_EXHAUSTED')
        r=self.run_side(exhausted);self.assertEqual(r['status'],'PARTIAL')
        self.assertIn('MEMORY_BUDGET_EXHAUSTED',[s['safe_reason_code'] for s in r['stages']])

    def test_reader_timeout_preserves_native(self):
        def timeout(*a):raise RuntimeError('REGION_TIMEOUT')
        r=self.run_side(timeout);self.assertTrue(r['native_token_ids']);self.assertIn('READER_TIMEOUT',[s['safe_reason_code'] for s in r['stages']])

    def test_missing_completed_artifact_cannot_claim_reader_success(self):
        self.run_side();(self.root/'run/DOCTR_VERIFICATION.json').unlink();r=self.run_side()
        self.assertEqual(r['status'],'PARTIAL');self.assertTrue(r['primary_observations']);self.assertFalse(r['secondary_observations'])

    def test_pixel_grid_edge_is_preserved_but_excluded_from_evidence(self):
        from src.demo_pipeline.readers import raster_bounds
        side=self.sample['sides']['structural'];runner=Runner()
        def edge(name,side,image,primary):
            result=runner(name,side,image,primary)
            if name=='DOCTR_VERIFICATION':
                envelope=raster_bounds(side);x0,y0,x1,y1=envelope
                result['tokens'][0]['polygon_pdf']=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]
            return result
        r=self.run_side(edge);self.assertTrue(r['secondary_observations'])
        self.assertTrue(r['boundary_excluded_token_ids']);self.assertEqual(r['crop_bbox_pdf'],side['context']['crop_bbox_pdf'])
        self.assertTrue(all(t not in r['authoritative_token_ids'] for t in r['boundary_excluded_token_ids']))
        self.assertEqual(r['secondary_observations'][0]['source_scope_status'],'REGISTERED_CROP_EDGE_REVIEW_REQUIRED')

    def test_nonempty_partial_reader_is_not_labelled_complete(self):
        runner=Runner()
        def partial(name,*args):
            payload=runner(name,*args)
            if name=='PADDLE_OCR':payload.update(status='PARTIAL',warnings=['PARTIAL_READER_FIXTURE'])
            return payload
        r=self.run_side(partial);self.assertEqual(r['status'],'PARTIAL');self.assertTrue(r['primary_observations'])
        self.assertEqual(next(s for s in r['stages'] if s['stage']=='PADDLE_OCR')['status'],'PARTIAL')

    def test_tiled_timeout_gets_only_one_budgeted_continuation(self):
        from src.structural.router import BudgetExceeded
        runner=Runner();attempts=[]
        models={'paddle:fixture':{'weight':'synthetic'},'doctr':{str(i):'synthetic' for i in range(4)}}
        def bounded(factory,*args,**kwargs):
            attempts.append(factory.kind)
            if len(attempts)==1:raise BudgetExceeded('REGION_TIMEOUT')
            return runner(factory.kind,factory.side,Path(factory.image),factory.primary),{}
        with patch('src.demo_pipeline.engine.model_binding',return_value=models),patch('src.demo_pipeline.engine.bounded_call',side_effect=bounded):
            r=execute_side(self.path,self.m,self.sample,'structural',self.root,self.root/'continuation',replace(self.profile,tiled_threshold_pixels=1),store=self.store)
        self.assertEqual(attempts,['PADDLE_OCR','PADDLE_OCR','DOCTR_VERIFICATION']);self.assertTrue(r['metrics']['PADDLE_OCR']['continued_after_timeout'])


class RotationTests(unittest.TestCase):
    def test_four_rotations_preserve_original_pdf_geometry(self):
        for angle in (0,90,180,270):
            with self.subTest(angle=angle),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);fixture(root,angle);reg=CuratedRegistry(root/'prepared',root);p,m,s=reg.sample(next(iter(reg.samples)));role=next(iter(s['sides']))
                r=execute_side(p,m,s,role,root,root/'run',Profile(diagnostic_ocr=True),store=AuthenticatedArtifacts(root/'auth'),stage_runner=Runner())
                self.assertEqual(r['page']['page_rotation_degrees'],angle)
                for t in r['tokens']:
                    self.assertEqual(t['document_sha256'],m['sources'][role]['document_sha256']);self.assertEqual(t['coordinate_frame'],'ROTATED_PAGE_POINTS')


class VisualTests(unittest.TestCase):
    setUp=PipelineTests.setUp
    def consent(self,role='structural'):
        sample=next(s for s in self.m['samples'] if role in s['sides'])
        entry,selection,pdf=register_entry(self.path,self.m,sample,role,self.root)
        limits=Limits(per_run=1,per_document=1,per_page=1,per_region=1,image_pixels=4_000_000,image_bytes=8_000_000,timeout_seconds=10,total_seconds=30)
        config=Config(mode=Mode.MOCK,provider='mock',model='normalized-fixture',limits=limits,padding_points=0)
        auth=Authorization(selection.source['document_id'],selection.source['document_sha256'],'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',limits)
        return sample,entry,selection,Consent(sample['sample_id'],role,entry['crop_sha256'],time.time()+3600,auth,config)
    def provider(self):
        raw={'coordinate_contract':NORMALIZED_VERSION,'observations':[{'text':'Minimum depth 12 inches.','bbox_yxyx_1000':[100,100,800,900],'category':'NOTE',
            'quantity':'12','unit':'inches','token_ids':[],'header_token_ids':[],'conditions':[],'uncertain':False}]}
        return MockProvider(responses=(json.dumps(raw),))
    def test_role_correct_geotechnical_visual_proposal(self):
        sample,entry,selection,consent=self.consent('geotechnical')
        r=run_boundary(self.path,self.m,sample,'geotechnical',self.root,self.root/'visual',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=self.provider())
        self.assertEqual(r['status'],'REVIEW_REQUIRED');self.assertEqual(r['cloud_requests'],0);self.assertEqual(r['coordinate_contract'],NORMALIZED_VERSION)
        self.assertTrue(r['proposals']);p=r['proposals'][0]
        self.assertEqual(p['source']['role'],'geotechnical');self.assertEqual(p['source']['document_type'],'GEOTECHNICAL');self.assertEqual(p['evidence_status'],'VISUAL_PROPOSAL_ONLY')
        self.assertTrue(all(0<=x<=selection.source['page_width_points'] and 0<=y<=selection.source['page_height_points'] for x,y in p['polygon_pdf']))
    def test_structural_source_not_relabelled(self):
        _,entry,selection,_=self.consent();self.assertEqual(entry['role'],'structural');self.assertEqual(selection.source['document_type'],'STRUCTURAL_OR_DRAWING_SET')
    def test_unauthorized_never_reaches_provider(self):
        provider=self.provider()
        with patch.object(MockProvider,'interpret',side_effect=AssertionError('provider reached')):
            r=run_boundary(self.path,self.m,self.sample,'structural',self.root,self.root/'visual',self.root/'pilots',mock_provider=provider,verification_ready=True)
        self.assertEqual(r['status'],'NOT_AUTHORIZED');self.assertFalse((self.root/'visual').exists())
    def test_nonfinite_consent_expiry_rejected(self):
        _,_,_,consent=self.consent()
        for value in (float('nan'),float('inf')):
            with self.assertRaises(DemoError):replace(consent,expires_at=value)
    def test_stale_or_wrong_crop_denied(self):
        sample,_,_,consent=self.consent()
        for i,c in enumerate((replace(consent,expires_at=0),replace(consent,crop_sha256='0'*64),replace(consent,role='geotechnical'))):
            r=run_boundary(self.path,self.m,sample,'structural',self.root,self.root/('out'+str(i)),self.root/'pilots',consent=c,verification_ready=True,mock_provider=self.provider())
            self.assertEqual(r['status'],'NOT_AUTHORIZED')
    def test_consumed_mock_admission_not_reset(self):
        sample,_,_,consent=self.consent()
        run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'first',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=self.provider())
        with self.assertRaises(DemoError):run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'second',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=self.provider())
    def test_optional_provider_waits_for_verification(self):
        sample,_,_,consent=self.consent()
        r=run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'visual',self.root/'pilots',consent=consent,verification_ready=False,mock_provider=self.provider())
        self.assertEqual(r['status'],'DEFERRED');self.assertFalse((self.root/'visual').exists())
    def test_mock_provider_failure_preserves_consumed_admission(self):
        sample,_,_,consent=self.consent()
        with self.assertRaises(ValueError):run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'bad',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=MockProvider(responses=('{}',)))
        with self.assertRaises(DemoError):run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'retry',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=self.provider())



def fake_launcher(args,**kwargs):
    import subprocess
    args=list(args);args[2]='tests.demo_pipeline.fake_worker'
    return subprocess.Popen(args,**kwargs)


class APITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);fixture(self.root)
        self.app=create_app(sample_root=self.root/'prepared',job_root=self.root/'jobs',workspace=self.root,
            profile=Profile(diagnostic_ocr=True),launcher=fake_launcher)
        self.client=TestClient(self.app);self.client.__enter__();self.addCleanup(lambda:self.client.__exit__(None,None,None))
        self.samples=self.client.get('/api/v1/datasets/synthetic/samples').json()['samples'];self.sample_id=self.samples[0]['sample_id']
    def submit(self):
        r=self.client.post('/api/v1/extractions',json={'sample_id':self.sample_id});self.assertEqual(r.status_code,202);return r.json()['job_id']
    def wait(self,job):
        until=time.monotonic()+25
        while time.monotonic()<until:
            r=self.client.get('/api/v1/extractions/'+job).json()
            if r['status'] in {'COMPLETED','PARTIAL','FAILED','CANCELLED'}:return r
            time.sleep(.05)
        self.fail('bounded fake job did not finish')
    def test_datasets_details_and_previews(self):
        self.assertEqual(self.client.get('/api/v1/datasets').status_code,200)
        for sample in self.samples:
            r=self.client.get('/api/v1/samples/'+sample['sample_id']);self.assertEqual(r.status_code,200)
            for role in sample['sides']:
                image=self.client.get('/api/v1/samples/'+sample['sample_id']+'/preview',params={'side':role});self.assertEqual(image.status_code,200);self.assertTrue(image.content.startswith(b'\x89PNG'))
    def test_single_request_complete_configured_offline_job(self):
        job=self.submit();state=self.wait(job);self.assertEqual(state['status'],'COMPLETED',state)
        self.assertIn('stage_progress',state)
        r=self.client.get('/api/v1/extractions/'+job+'/results');self.assertEqual(r.status_code,200,r.text)
        result=r.json();self.assertFalse(result['engineering_verified']);self.assertFalse(result['cross_document_matching'])
        self.assertEqual(result['delivery_kind'],'AUTHENTICATED_MODEL_RESULTS_NO_INFERENCE')
    def test_unknown_sample_or_dataset(self):
        self.assertEqual(self.client.get('/api/v1/datasets/unknown/samples').status_code,404)
        self.assertEqual(self.client.post('/api/v1/extractions',json={'sample_id':'curated-sample-'+'0'*24}).status_code,404)
    def test_client_cannot_select_models_or_consent(self):
        for key in ('model','provider','source_path','api_key','mode','allow_cloud','enable_semantic_discovery','sides'):
            r=self.client.post('/api/v1/extractions',json={'sample_id':self.sample_id,key:'private-sentinel'})
            self.assertEqual(r.status_code,422);self.assertNotIn('private-sentinel',r.text)
    def test_oversized_body(self):
        r=self.client.post('/api/v1/extractions',content=b'x'*5000,headers={'Content-Type':'application/json'});self.assertEqual(r.status_code,413)
    def test_duplicate_request_reuses_without_inference(self):
        job=self.submit();self.wait(job)
        with patch('src.demo_pipeline.readers.ReaderFactory.run',side_effect=AssertionError('model inference on GET')):
            a=self.client.get('/api/v1/extractions/'+job+'/results');self.assertEqual(a.status_code,200,a.text)
            again=self.client.post('/api/v1/extractions',json={'sample_id':self.sample_id});self.assertTrue(again.json()['reused']);self.assertEqual(again.json()['job_id'],job)
    def test_saved_result_forgery_fails_authentication(self):
        job=self.submit();self.wait(job);p=self.root/'jobs'/job/'attempt-0001/results.json';v=load_json(p);side=next(iter(v['body']['sides'].values()));side['engineering_verified']=True;save_json(p,v)
        self.assertEqual(self.client.get('/api/v1/extractions/'+job+'/results').status_code,409)
    def test_source_modification_after_job(self):
        job=self.submit();self.wait(job)
        with (self.root/'structural.pdf').open('ab') as f:f.write(b'changed')
        self.assertEqual(self.client.get('/api/v1/extractions/'+job+'/results').status_code,409)
    def test_cancel_queued_or_running(self):
        job=self.submit();r=self.client.post('/api/v1/extractions/'+job+'/cancel');self.assertEqual(r.status_code,200);self.assertIn(r.json()['status'],{'CANCELLED','COMPLETED'})
    def test_resume_preserves_completed_inference(self):
        job=self.submit();self.client.post('/api/v1/extractions/'+job+'/cancel');self.wait(job)
        r=self.client.post('/api/v1/extractions/'+job+'/resume');self.assertEqual(r.status_code,202)
        state=self.wait(job);self.assertIn(state['status'],{'COMPLETED','PARTIAL'},state)
    def test_cors_remains_local(self):
        r=self.client.options('/api/v1/extractions',headers={'Origin':'https://example.com','Access-Control-Request-Method':'POST'})
        self.assertNotIn('access-control-allow-origin',r.headers)
    def test_end_to_end_authorized_mock_visual(self):
        # Install a server-owned mock consent, never supplied by the HTTP body.
        registry=self.app.state.registry;path,m,s=registry.sample(self.sample_id);role=next(iter(s['sides']))
        limits=Limits(per_run=1,per_document=1,per_page=1,per_region=1,image_pixels=4_000_000,image_bytes=8_000_000,total_seconds=30,timeout_seconds=10)
        entry,selection,pdf=register_entry(path,m,s,role,self.root)
        auth=Authorization(selection.source['document_id'],selection.source['document_sha256'],'mock',False,'BOUNDED_IMAGE_CROPS_ONLY',limits)
        consent=Consent(self.sample_id,role,entry['crop_sha256'],time.time()+3600,auth,Config(mode=Mode.MOCK,provider='mock',model='fixture',limits=limits,padding_points=0))
        self.app.state.jobs.visual_service=VisualService({self.sample_id:consent},mock_provider=VisualTests.provider(self))
        job=self.submit();state=self.wait(job);self.assertIn(state['status'],{'COMPLETED','PARTIAL'},state)
        response=self.client.get('/api/v1/extractions/'+job+'/results');self.assertEqual(response.status_code,200,response.text)
        side=next(iter(response.json()['sides'].values()));self.assertTrue(side['visual_proposals'])
        self.assertEqual(next(stage for stage in side['stages'] if stage['stage']=='GEMINI_VISUAL')['status'],'REVIEW_REQUIRED')
        self.assertTrue(all(p['evidence_status']=='VISUAL_PROPOSAL_ONLY' for p in side['visual_proposals']))

    def test_worker_crash_is_redacted(self):
        def fail(*a,**k):raise RuntimeError('PRIVATE_CREDENTIAL_SENTINEL')
        self.app.state.jobs.launcher=fail;job=self.submit();state=self.wait(job)
        self.assertEqual(state['status'],'FAILED');self.assertNotIn('PRIVATE_CREDENTIAL_SENTINEL',json.dumps(state))

    def test_timeout_terminates_fixed_worker(self):
        import subprocess,sys
        def sleeper(args,**kwargs):return subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'],**kwargs)
        self.app.state.jobs.launcher=sleeper;self.app.state.jobs.timeout=.15
        job=self.submit();state=self.wait(job);self.assertEqual(state['status'],'FAILED');self.assertEqual(state['failure_reason'],'WORKER_TIMEOUT')

    def test_partial_primary_is_visible_before_secondary_finishes(self):
        def slow(args,**kwargs):
            kwargs['env']['TRACE_C_TEST_SECONDARY_SLEEP']='2'
            return fake_launcher(args,**kwargs)
        self.app.state.jobs.launcher=slow;job=self.submit();until=time.monotonic()+15;partial=None
        while time.monotonic()<until:
            state=self.client.get('/api/v1/extractions/'+job).json()
            if state.get('partial_results_available') and state['status']=='RUNNING':
                response=self.client.get('/api/v1/extractions/'+job+'/results')
                if response.status_code==200:partial=response.json();break
            time.sleep(.04)
        self.assertIsNotNone(partial);self.assertTrue(partial['partial'])
        side=next(iter(partial['sides'].values()));self.assertTrue(side['stage_observations']['PADDLE_OCR']['tokens']);self.assertFalse(side['evidence_v1'])
        self.wait(job)

    def test_progress_authentication_cannot_be_rehashed(self):
        job=self.submit();self.wait(job);p=self.root/'jobs'/job/'attempt-0001/progress.json';value=load_json(p);value['body']['stages']={};save_json(p,value)
        self.assertEqual(self.client.get('/api/v1/extractions/'+job).status_code,409)

    def test_new_job_cannot_reset_consumed_visual_admission(self):
        self.test_end_to_end_authorized_mock_visual()
        pilot=self.root/'outputs/demo_pipeline_visual_pilots'
        before={str(p):p.read_bytes() for p in pilot.glob('*.json')}
        self.app.state.jobs.profile=replace(self.app.state.jobs.profile,stage_seconds=80)
        job=self.submit();state=self.wait(job);self.assertEqual(state['status'],'PARTIAL',state)
        result=self.client.get('/api/v1/extractions/'+job+'/results');self.assertEqual(result.status_code,200,result.text)
        side=next(iter(result.json()['sides'].values()));self.assertFalse(side['visual_proposals'])
        self.assertEqual(next(s for s in side['stages'] if s['stage']=='GEMINI_VISUAL')['safe_reason_code'],'ADMISSION_CONSUMED')
        self.assertEqual(before,{str(p):p.read_bytes() for p in pilot.glob('*.json')})

    def test_partial_job_resume_reuses_primary_inference(self):
        def fail_once(args,**kwargs):
            kwargs['env']['TRACE_C_TEST_SECONDARY_FAIL_ONCE']='1'
            return fake_launcher(args,**kwargs)
        self.app.state.jobs.launcher=fail_once;job=self.submit();state=self.wait(job);self.assertEqual(state['status'],'PARTIAL',state)
        first=self.client.get('/api/v1/extractions/'+job+'/results').json()
        raw_path=self.root/'jobs'/job/'inference'/next(iter(first['sides']))/'PADDLE_OCR.json';raw_before=raw_path.read_bytes()
        resumed=self.client.post('/api/v1/extractions/'+job+'/resume');self.assertEqual(resumed.status_code,202)
        state=self.wait(job);self.assertEqual(state['status'],'COMPLETED',state)
        result=self.client.get('/api/v1/extractions/'+job+'/results').json();side=next(iter(result['sides'].values()))
        self.assertIn('PADDLE_OCR',side['cached_stages']);self.assertEqual(raw_before,raw_path.read_bytes())
        original=next(iter(first['sides'].values()))['primary_observations']
        fields=('token_id','text','polygon_pdf','confidence','document_sha256')
        self.assertEqual([{k:t[k] for k in fields} for t in side['primary_observations']],[{k:t[k] for k in fields} for t in original])
        self.assertTrue((self.root/'jobs'/job/'attempt-0001/results.json').exists())


class RasterTests(unittest.TestCase):
    def test_zero_native_visual_sample_admitted_and_ocr_routed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture(root,raster=True);reg=CuratedRegistry(root/'prepared',root)
            sample_id=next(k for k in reg.samples if reg.sample(k)[2]['sides'].get('structural',{}).get('observation_kind')=='SOURCE_BOUND_VISUAL_REGION')
            p,m,s=reg.sample(sample_id);self.assertEqual(s['sides']['structural']['context_observations'],[])
            r=execute_side(p,m,s,'structural',root,root/'run',Profile(),store=AuthenticatedArtifacts(root/'auth'),stage_runner=Runner())
            self.assertFalse(r['native_token_ids']);self.assertTrue(r['primary_observations']);self.assertFalse(r['diagnostic_ocr_only'])
            self.assertEqual(next(s for s in r['stages'] if s['stage']=='OCR_ROUTING')['safe_reason_code'],'OCR_REQUIRED')


class BoundarySafetyTests(unittest.TestCase):
    setUp=PipelineTests.setUp
    consent=VisualTests.consent
    provider=VisualTests.provider
    def test_live_configuration_alone_cannot_initialize_provider(self):
        from src.structural.visual.authorization import CloudAuthorization
        sample,entry,selection,mock=self.consent()
        config=replace(mock.config,mode=Mode.LIVE,provider='gemini',model='gemini-configurable')
        auth=CloudAuthorization(selection.source['document_id'],selection.source['document_sha256'],'gemini',True,'BOUNDED_IMAGE_CROPS_ONLY',config.limits,
            pilot_id='synthetic-not-live',model=config.model,approved_crops={selection.manifest()['selection_id']:entry['crop_sha256']},
            owner_approved=True,free_tier_data_use_accepted=True,operator_confirmed=True,coordinate_contract_version=NORMALIZED_VERSION)
        consent=replace(mock,authorization=auth,config=config)
        with patch('src.structural.visual.gemini.LiveGeminiAdapter',side_effect=AssertionError('live provider initialized')):
            r=run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'visual',self.root/'pilots',consent=consent,verification_ready=True)
        self.assertEqual(r['status'],'NOT_AUTHORIZED');self.assertFalse((self.root/'visual').exists())
    def test_mock_cannot_open_network(self):
        sample,_,_,consent=self.consent()
        with self.assertRaises(DemoError):run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'visual',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=MockProvider(try_network=True))
    def test_wrong_coordinate_version_and_fabricated_citation_rejected(self):
        sample,_,_,consent=self.consent()
        for i,raw in enumerate(({'coordinate_contract':'guess','observations':[]},
            {'coordinate_contract':NORMALIZED_VERSION,'observations':[{'text':'12 inches','bbox_yxyx_1000':[0,0,1000,1000],
                'category':'TEXT','quantity':'12','unit':'inches','token_ids':['fabricated'],'header_token_ids':[],'conditions':[],'uncertain':False}]})):
            with self.assertRaises(ValueError):run_boundary(self.path,self.m,sample,'structural',self.root,self.root/('v'+str(i)),self.root/('pilot'+str(i)),consent=consent,verification_ready=True,mock_provider=MockProvider(responses=(json.dumps(raw),)))
    def test_symlink_crop_cannot_reach_provider(self):
        sample,_,_,consent=self.consent();side=sample['sides']['structural'];image=self.path.parent/side['png_path'];target=self.root/'other.png';image.rename(target);image.symlink_to(target)
        with self.assertRaises(DemoError):run_boundary(self.path,self.m,sample,'structural',self.root,self.root/'visual',self.root/'pilots',consent=consent,verification_ready=True,mock_provider=self.provider())


class LegacyCompatibilityTests(unittest.TestCase):
    def test_existing_api_contract_and_manifest_unchanged(self):
        import tests.demo.test_backend as old
        from src.demo.samples import prepare_dataset
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);catalog=old.fixture(root);m=prepare_dataset(root,root/'legacy','oaks',catalog=catalog)
            app=create_app(sample_root=root/'legacy',job_root=root/'jobs',workspace=root)
            with TestClient(app) as client:
                s=m['samples'][0];response=client.post('/api/v1/extractions',json={'sample_id':s['sample_id'],'sides':list(s['sides']),'mode':'offline','enable_semantic_discovery':True})
                self.assertEqual(response.status_code,202);self.assertEqual(client.get('/api/v1/samples/'+s['sample_id']).status_code,200)


class TiledAdapterTests(unittest.TestCase):
    setUp=PipelineTests.setUp
    def test_existing_tiles_resume_without_repeating_completed_inference(self):
        from src.demo_pipeline.readers import tiled_primary
        side=self.sample['sides']['structural'];image=self.path.parent/side['png_path']
        predictor=Predictor(side['observation']['text']);backend=PaddleOCRBackend(predictor=predictor)
        first,metrics=tiled_primary(backend,side,image,self.profile,self.root,self.root/'tile_work')
        self.assertGreater(metrics['tile_count'],1);self.assertGreater(predictor.calls,0);self.assertTrue(first.tokens)
        second_predictor=Predictor(side['observation']['text']);second_backend=PaddleOCRBackend(predictor=second_predictor)
        second,again=tiled_primary(second_backend,side,image,self.profile,self.root,self.root/'tile_work')
        self.assertEqual(second_predictor.calls,0);self.assertEqual(first.to_dict(),second.to_dict());self.assertTrue(again['durable_checkpoints'])
    def test_tiled_geotechnical_original_source_and_rotation(self):
        from src.demo_pipeline.readers import tiled_primary
        sample=next(s for s in self.m['samples'] if 'geotechnical' in s['sides']);side=sample['sides']['geotechnical']
        result,metrics=tiled_primary(PaddleOCRBackend(predictor=Predictor(side['observation']['text'])),side,self.path.parent/side['png_path'],self.profile,self.root,self.root/'geo_tiles')
        self.assertEqual(result.context.document_type,'GEOTECHNICAL');self.assertTrue(all(t.document_id==side['source']['document_id'] for t in result.tokens))
        self.assertTrue(all(t.tile_id for t in result.tokens));self.assertLessEqual(metrics['inference_attempts'],self.profile.max_primary_calls)
    def test_tiled_checkpoint_config_changes_rejected(self):
        from src.demo_pipeline.readers import tiled_primary
        side=self.sample['sides']['structural'];image=self.path.parent/side['png_path']
        tiled_primary(PaddleOCRBackend(predictor=Predictor(side['observation']['text'])),side,image,self.profile,self.root,self.root/'tiles')
        with self.assertRaises(ValueError):tiled_primary(PaddleOCRBackend(predictor=Predictor(side['observation']['text'])),side,image,replace(self.profile,max_primary_calls=8),self.root,self.root/'tiles')

    def test_tile_admissions_survive_resumption(self):
        from src.demo_pipeline.readers import tiled_primary
        side=self.sample['sides']['structural'];image=self.path.parent/side['png_path'];profile=replace(self.profile,max_primary_calls=1)
        p=Predictor(side['observation']['text']);tiled_primary(PaddleOCRBackend(predictor=p),side,image,profile,self.root,self.root/'limited')
        self.assertEqual(p.calls,1)
        q=Predictor(side['observation']['text']);_,metrics=tiled_primary(PaddleOCRBackend(predictor=q),side,image,profile,self.root,self.root/'limited')
        self.assertEqual(q.calls,0);self.assertEqual(metrics['admitted_primary_calls'],1)
