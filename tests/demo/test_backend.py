"""Synthetic source-bound preparation, offline extraction and process/API guards."""
import copy
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import pymupdf as fitz
try:
    from fastapi.testclient import TestClient
    from apps.api.main import create_app
except ModuleNotFoundError:
    TestClient=None
    create_app=None

from src.demo.contracts import (DemoError,PreparationConfig,checked,seal,save_json,load_json,identifier,unseal,digest)
from src.demo.samples import prepare_dataset,validate_dataset,anchor
from src.demo.registry import Registry
from src.demo.jobs import Jobs
from src.demo.extraction import extract_side
from src.ocr.rendering import sha256_file
from src.ocr.artifacts import native_tokens,token_record,candidates_from_tokens
from src.ocr.models import OCRPageContext
from src.ingestion.document_pair import create_explicit_pair
from src.comparison.build_comparison_inventory import build_inventory


def fixture(root,rotation=0,dataset='oaks'):
    for role in ('geotechnical','structural'):
        doc=fitz.open();p=doc.new_page(width=600,height=700)
        texts=['Allowable bearing pressure 1500 psf.' if role=='geotechnical' else 'Foundation bearing pressure 1500 psf.',
            'Minimum footing embedment depth 12 inches.',
            'Relative compaction minimum 95 percent.',
            'Minimum footing width 24 inches.',
            'Material specification: galvanized steel.']
        for i,text in enumerate(texts):p.insert_text((40,60+60*i),text,fontsize=11)
        p.set_rotation(rotation);doc.save(root/(role+'.pdf'));doc.close()
    pair=create_explicit_pair(root/'geotechnical.pdf',root/'structural.pdf',project_id='synthetic',workspace=root).to_dict()
    run=root/'existing';(run/'separated_documents').mkdir(parents=True);(run/'comparisons').mkdir()
    save_json(run/'separated_documents/document_pair_manifest.json',pair)
    save_json(run/'pipeline_summary.json',{'pair':{role+'_document_id':pair[role]['document_id'] for role in ('geotechnical','structural')}})
    pages=[];candidates=[]
    for role in ('geotechnical','structural'):
        source=pair[role]
        with fitz.open(root/(role+'.pdf')) as doc:
            p=doc[0];context=OCRPageContext(source['document_id'],source['document_name'],1,p.rect.width,p.rect.height,source['document_type'])
            page={**source,'page':1,'page_number':1,'page_type':'GEOTECHNICAL' if role=='geotechnical' else 'STRUCTURAL',
                'sheet':None,'coordinate_frame':'ROTATED_PAGE_POINTS','project_id':'synthetic'}
            ts=[token_record(t,page) for t in native_tokens(p,context)]
            pages.append(page);candidates+=candidates_from_tokens(ts,page)
    (run/'evidence_candidates.jsonl').write_text(''.join(json.dumps(c)+'\n' for c in candidates))
    (run/'comparisons/comparison_inventory.jsonl').write_text(''.join(json.dumps(c)+'\n' for c in build_inventory(pages,candidates)))
    catalog={dataset:{'run':'existing','hashes':{role:pair[role]['document_sha256'] for role in ('geotechnical','structural')}}}
    return catalog


class SampleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.catalog=fixture(self.root)
        self.m=prepare_dataset(self.root,self.root/'prepared','oaks',catalog=self.catalog,config=PreparationConfig(max_samples=3))
        self.path=self.root/'prepared/oaks/manifest.json'

    def test_preparation_and_independent_validation(self):
        m=validate_dataset(self.path,workspace=self.root,independent=True)
        self.assertEqual(m,self.m);self.assertTrue(m['samples']);self.assertTrue((self.path.parent/'review.html').is_file())
        self.assertTrue(all(s['pairing_status']!='VERIFIED_MATCH' for s in m['samples']))

    def test_both_previews_are_source_bound(self):
        reg=Registry(self.root/'prepared',self.root);s=next(s for s in self.m['samples'] if len(s['sides'])==2)
        for role in s['sides']:
            data,h=reg.preview(s['sample_id'],role);self.assertTrue(data.startswith(b'\x89PNG'))
            self.assertEqual(__import__('hashlib').sha256(data).hexdigest(),h)

    def test_deterministic_preparation(self):
        other=prepare_dataset(self.root,self.root/'second','oaks',catalog=self.catalog,config=PreparationConfig(max_samples=3))
        self.assertEqual(other,self.m)

    def test_no_overwrite(self):
        with self.assertRaises(DemoError):prepare_dataset(self.root,self.root/'prepared','oaks',catalog=self.catalog)

    def test_unknown_dataset(self):
        with self.assertRaises(DemoError):prepare_dataset(self.root,self.root/'new','unknown',catalog=self.catalog)

    def test_missing_source(self):
        (self.root/'structural.pdf').unlink()
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_source_tampering(self):
        with (self.root/'structural.pdf').open('ab') as f:f.write(b'changed')
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_png_tampering(self):
        s=self.m['samples'][0];side=next(iter(s['sides'].values()))
        p=self.path.parent/side['png_path'];p.write_bytes(b'bad png')
        with self.assertRaises(Exception):validate_dataset(self.path,workspace=self.root)

    def test_missing_png(self):
        side=next(iter(self.m['samples'][0]['sides'].values()));(self.path.parent/side['png_path']).unlink()
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_symlink_rejected(self):
        side=next(iter(self.m['samples'][0]['sides'].values()));p=self.path.parent/side['png_path']
        data=p.read_bytes();p.unlink();(self.root/'other.png').write_bytes(data);p.symlink_to(self.root/'other.png')
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_path_traversal_and_reserved_data(self):
        for p in ('../private.pdf','/tmp/secret','test_data/private.pdf'):
            with self.assertRaises(DemoError):checked(self.root,p)

    def mutate(self,fn):
        m=copy.deepcopy(self.m);fn(m)
        for s in m['samples']:s['sample_id']=identifier('sample-',{k:v for k,v in s.items() if k!='sample_id'})
        save_json(self.path,seal({k:v for k,v in m.items() if k!='integrity_sha256'}))

    def test_rehashed_invalid_geometry(self):
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values()))['crop_bbox_pdf'].__setitem__(0,-1))
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_fabricated_candidate_even_if_rehashed(self):
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values()))['source_candidate_ids'].__setitem__(0,'fabricated'))
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_invalid_manifest_version(self):
        self.mutate(lambda m:m.update(schema_version=2))
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_manifest_corrupt_json(self):
        self.path.write_text('{invalid')
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_clipped_text_not_accepted(self):
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values()))['crop_bbox_pdf'].__setitem__(2,50))
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_native_extraction_and_semantics(self):
        s=next(s for s in self.m['samples'] if 'structural' in s['sides'])
        with patch.object(socket.socket,'connect',side_effect=AssertionError('network')):
            r=extract_side(self.m,s,'structural',directory=self.path.parent,workspace=self.root)
        self.assertEqual(r['cloud_requests'],0);self.assertTrue(r['tokens']);self.assertTrue(r['semantic_v2'])
        self.assertTrue(all(c['evidence_status']!='FOUND' for c in r['semantic_v2']))
        self.assertTrue(all(c['source']['document_sha256']==self.m['sources']['structural']['document_sha256'] for c in r['semantic_v2']))

    def test_geotechnical_contract_is_not_v2(self):
        s=next(s for s in self.m['samples'] if 'geotechnical' in s['sides'])
        r=extract_side(self.m,s,'geotechnical',directory=self.path.parent,workspace=self.root)
        self.assertIsNone(r['semantic_v2']);self.assertTrue(r['evidence_v1'])
        self.assertTrue(all(e['schema_version']==1 for e in r['evidence_v1']))

    def test_semantics_default_opt_out_preserves_v1(self):
        s=next(s for s in self.m['samples'] if 'structural' in s['sides'])
        a=extract_side(self.m,s,'structural',directory=self.path.parent,workspace=self.root,semantic=False)
        b=extract_side(self.m,s,'structural',directory=self.path.parent,workspace=self.root)
        self.assertEqual(a['evidence_v1'],b['evidence_v1']);self.assertEqual(a['semantic_v2'],[])


class AdditionalPreparationTests(unittest.TestCase):
    def test_four_rotations(self):
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);cat=fixture(root,rotation)
                m=prepare_dataset(root,root/'prepared','oaks',catalog=cat,config=PreparationConfig(max_samples=1))
                self.assertTrue(m['samples']);validate_dataset(root/'prepared/oaks/manifest.json',workspace=root,independent=True)
                self.assertTrue(all(s['page_rotation_degrees']==rotation for c in m['samples'] for s in c['sides'].values()))

    def test_san_gabriel_synthetic_preparation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cat=fixture(root,dataset='san_gabriel')
            m=prepare_dataset(root,root/'prepared','san_gabriel',catalog=cat)
            self.assertTrue(m['samples']);self.assertEqual(m['dataset_id'],'san_gabriel')

    def test_pixel_budget_and_missing_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cat=fixture(root)
            m=prepare_dataset(root,root/'prepared','oaks',catalog=cat,config=PreparationConfig(max_pixels=1))
            self.assertEqual(m['samples'],[]);self.assertTrue(m['omissions'])

    def test_single_sided_without_fake_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cat=fixture(root)
            inventory=root/'existing/comparisons/comparison_inventory.jsonl'
            rows=[json.loads(l) for l in inventory.read_text().splitlines()]
            for row in rows:row['drawing_candidates']=[]
            inventory.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            m=prepare_dataset(root,root/'prepared','oaks',catalog=cat)
            self.assertTrue(m['samples']);self.assertTrue(all(s['pairing_status']=='SINGLE_SIDED' for s in m['samples']))
            self.assertFalse(list((root/'prepared').rglob('structural/*.png')))


@unittest.skipIf(TestClient is None,'Install optional requirements-demo.txt for API tests')
class APITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        cat=fixture(self.root)
        self.m=prepare_dataset(self.root,self.root/'prepared','oaks',catalog=cat,config=PreparationConfig(max_samples=1))
        self.sample=self.m['samples'][0]
        self.app=create_app(workspace=self.root,sample_root=self.root/'prepared',job_root=self.root/'jobs')
        self.client=TestClient(self.app,raise_server_exceptions=False);self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        for attr in ('connect','connect_ex'):
            blocker=patch.object(socket.socket,attr,side_effect=AssertionError('OUTBOUND_NETWORK_FORBIDDEN'))
            blocker.start();self.addCleanup(blocker.stop)

    def payload(self):return {'sample_id':self.sample['sample_id'],'sides':list(self.sample['sides']),'mode':'offline','enable_semantic_discovery':True}

    def wait(self,job):
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            r=self.client.get('/api/v1/extractions/'+job).json()
            if r['status'] in {'COMPLETED','PARTIAL','FAILED','CANCELLED'}:return r
            time.sleep(.05)
        self.fail('job deadline')

    def test_dataset_sample_details_and_both_images(self):
        self.assertEqual(self.client.get('/api/v1/datasets').status_code,200)
        self.assertEqual(len(self.client.get('/api/v1/datasets/oaks/samples').json()['samples']),1)
        base='/api/v1/samples/'+self.sample['sample_id']
        self.assertFalse(self.client.get(base).json()['capabilities']['geotechnical_semantic_v2'])
        for side in self.sample['sides']:
            r=self.client.get(base+'/preview',params={'side':side});self.assertEqual(r.status_code,200);self.assertTrue(r.content.startswith(b'\x89PNG'))

    def test_unknown_ids_paths_and_safe_validation(self):
        for url in ('/api/v1/datasets/unknown/samples','/api/v1/samples/unknown','/api/v1/extractions/unknown'):
            self.assertEqual(self.client.get(url).status_code,404)
        p=self.payload();p['source_path']='../../.env'
        r=self.client.post('/api/v1/extractions',json=p)
        self.assertEqual(r.status_code,422);self.assertNotIn('.env',r.text)

    def test_unauthorized_cloud_mode(self):
        p=self.payload();p['mode']='LIVE';self.assertEqual(self.client.post('/api/v1/extractions',json=p).status_code,422)

    def test_oversized_body(self):
        self.assertEqual(self.client.post('/api/v1/extractions',content=b'x'*5000).status_code,413)

    def test_duplicate_sides_rejected(self):
        p=self.payload();p['sides']=['structural','structural'];self.assertEqual(self.client.post('/api/v1/extractions',json=p).status_code,404)

    def test_cors_narrow(self):
        r=self.client.get('/api/v1/datasets',headers={'Origin':'https://untrusted.example'})
        self.assertNotIn('access-control-allow-origin',r.headers)
        r=self.client.get('/api/v1/datasets',headers={'Origin':'http://localhost:3000'})
        self.assertEqual(r.headers['access-control-allow-origin'],'http://localhost:3000')

    def test_process_job_results_and_reuse(self):
        r=self.client.post('/api/v1/extractions',json=self.payload());self.assertEqual(r.status_code,202,r.text)
        job=r.json()['job_id'];state=self.wait(job)
        self.assertEqual(state['status'],'COMPLETED',state)
        result=self.client.get('/api/v1/extractions/'+job+'/results')
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json()['cloud_requests'],0);self.assertFalse(result.json()['compliance_checked'])
        self.assertTrue(result.json()['sides']['structural']['semantic_v2'])
        reused=self.client.post('/api/v1/extractions',json=self.payload()).json()
        self.assertEqual(reused['job_id'],job);self.assertTrue(reused['reused'])

    def test_cancel_job(self):
        r=self.client.post('/api/v1/extractions',json=self.payload());job=r.json()['job_id']
        cancelled=self.client.post('/api/v1/extractions/'+job+'/cancel')
        self.assertEqual(cancelled.status_code,200);self.assertEqual(cancelled.json()['status'],'CANCELLED')
        self.assertEqual(self.client.get('/api/v1/extractions/'+job+'/results').status_code,409)

    def test_unknown_side_and_source_modification(self):
        with (self.root/'structural.pdf').open('ab') as f:f.write(b'changed')
        r=self.client.get('/api/v1/samples/'+self.sample['sample_id']+'/preview?side=structural')
        self.assertEqual(r.status_code,409)

    def test_worker_crash_sanitized(self):
        def crash(*a,**k):raise RuntimeError('private key and text should never escape')
        self.app.state.jobs.launcher=crash
        job=self.client.post('/api/v1/extractions',json=self.payload()).json()['job_id']
        state=self.wait(job);self.assertEqual(state['status'],'FAILED');self.assertEqual(state['failure_reason'],'WORKER_FAILED')
        self.assertNotIn('private',json.dumps(state))



# Deliberately separate from original engine tests; these never open development PDFs.
@unittest.skipIf(TestClient is None,'Install optional demo dependencies')
class JobSafetyTests(unittest.TestCase):
    setUp=APITests.setUp
    payload=APITests.payload
    wait=APITests.wait

    def test_timeout_and_no_automatic_retry(self):
        import sys
        calls=[]
        def sleeping(args,**kwargs):
            calls.append(1)
            return subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'],**kwargs)
        self.app.state.jobs.launcher=sleeping;self.app.state.jobs.timeout=.2
        job=self.client.post('/api/v1/extractions',json=self.payload()).json()['job_id']
        state=self.wait(job);self.assertEqual(state['failure_reason'],'WORKER_TIMEOUT');self.assertEqual(len(calls),1)

    def test_queue_exhaustion_and_running_cancellation(self):
        import sys
        def sleeping(args,**kwargs):return subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'],**kwargs)
        self.app.state.jobs.launcher=sleeping;self.app.state.jobs.max_pending=1
        p=self.payload();job=self.client.post('/api/v1/extractions',json=p).json()['job_id']
        p['enable_semantic_discovery']=False
        self.assertEqual(self.client.post('/api/v1/extractions',json=p).status_code,429)
        self.assertEqual(self.client.post('/api/v1/extractions/'+job+'/cancel').json()['status'],'CANCELLED')

    def test_restart_marks_unfinished_job_explicitly(self):
        root=self.root/'recovery';job='job-'+'a'*24;(root/job).mkdir(parents=True)
        save_json(root/job/'status.json',seal({'job_id':job,'status':'RUNNING','stage':'NATIVE'}))
        jobs=Jobs(self.app.state.registry,root)
        try:self.assertEqual(jobs.status(job)['failure_reason'],'SERVER_RESTART_INTERRUPTED_JOB')
        finally:jobs.close()

    def test_corrupt_checkpoint_rejected(self):
        root=self.root/'corrupt';job='job-'+'b'*24;(root/job).mkdir(parents=True)
        (root/job/'status.json').write_text('invalid')
        with self.assertRaises(DemoError):Jobs(self.app.state.registry,root)

    def test_exclusive_job_store(self):
        with self.assertRaises(DemoError):Jobs(self.app.state.registry,self.root/'jobs')

    def test_partial_result_and_explicit_failure(self):
        import sys
        def partial_worker(args,**kwargs):
            output=Path(args[args.index('--output')+1])
            r=extract_side(self.m,self.sample,'structural',directory=self.root/'prepared/oaks',workspace=self.root)
            save_json(output/'results.json',seal({'sides':{'structural':r},'failures':{'geotechnical':'TEST_SIDE_FAILURE'},'cloud_requests':0}))
            return subprocess.Popen([sys.executable,'-c','pass'],**kwargs)
        self.app.state.jobs.launcher=partial_worker
        job=self.client.post('/api/v1/extractions',json=self.payload()).json()['job_id']
        self.assertEqual(self.wait(job)['status'],'PARTIAL')
        result=self.client.get('/api/v1/extractions/'+job+'/results')
        self.assertEqual(result.status_code,200);self.assertIn('geotechnical',result.json()['failures'])

    def test_forged_saved_evidence_rejected_after_rehash(self):
        job=self.client.post('/api/v1/extractions',json=self.payload()).json()['job_id']
        self.assertEqual(self.wait(job)['status'],'COMPLETED')
        directory=self.root/'jobs'/job
        r=unseal(load_json(directory/'results.json'))
        r['sides']['geotechnical']['evidence_v1'][0]['value']='999999'
        save_json(directory/'results.json',seal(r))
        state=unseal(load_json(directory/'status.json'));state['result_sha256']=digest(r);save_json(directory/'status.json',seal(state))
        reply=self.client.get('/api/v1/extractions/'+job+'/results')
        self.assertEqual(reply.status_code,409);self.assertEqual(reply.json()['error'],'INVALID_SAVED_EVIDENCE')

    def test_changed_input_inventory_rejected(self):
        with (self.root/'existing/evidence_candidates.jsonl').open('a') as f:f.write('{}\n')
        self.assertEqual(self.client.get('/api/v1/datasets').status_code,409)

    def test_symlink_job_store_escape(self):
        (self.root/'job-link').symlink_to(self.root/'jobs',target_is_directory=True)
        with self.assertRaises(DemoError):Jobs(self.app.state.registry,self.root/'job-link')

    def test_invalid_mode_and_secret_fields_not_echoed(self):
        p=self.payload();p['api_key']='fake-secret-for-redaction';p['mode']='mock'
        r=self.client.post('/api/v1/extractions',json=p)
        self.assertEqual(r.status_code,422);self.assertNotIn('fake-secret-for-redaction',r.text)

    def test_partial_saved_while_running_is_accessible(self):
        # A valid partial file is independently reconstructed before it can be returned.
        import sys
        def partial_sleep(args,**kwargs):
            output=Path(args[args.index('--output')+1])
            r=extract_side(self.m,self.sample,'structural',directory=self.root/'prepared/oaks',workspace=self.root)
            save_json(output/'partial.json',seal({'sides':{'structural':r},'failures':{},'elapsed_seconds':0.1}))
            return subprocess.Popen([sys.executable,'-c','import time; time.sleep(10)'],**kwargs)
        self.app.state.jobs.launcher=partial_sleep
        job=self.client.post('/api/v1/extractions',json=self.payload()).json()['job_id']
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if (self.root/'jobs'/job/'partial.json').is_file():break
            time.sleep(.02)
        r=self.client.get('/api/v1/extractions/'+job+'/results')
        self.assertEqual(r.status_code,200);self.assertTrue(r.json()['partial'])
        self.client.post('/api/v1/extractions/'+job+'/cancel')

class ManifestBindingTests(unittest.TestCase):
    setUp=SampleTests.setUp
    mutate=SampleTests.mutate

    def test_source_role_cannot_be_reassigned(self):
        self.mutate(lambda m:m['sources']['geotechnical'].update(role='structural'))
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)

    def test_unexpected_side_fields_are_rejected(self):
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values())).update(api_key='fake'))
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)



@unittest.skipIf(TestClient is None,'Install optional demo dependencies')
class RegistryAttestationTests(unittest.TestCase):
    setUp=APITests.setUp

    def test_runtime_png_tampering_still_rejected(self):
        side=next(iter(self.sample['sides'].values()))
        (self.root/'prepared/oaks'/side['png_path']).write_bytes(b'changed')
        self.assertEqual(self.client.get('/api/v1/datasets').status_code,409)

    def test_rehashed_manifest_cannot_replace_startup_attestation(self):
        path=self.root/'prepared/oaks/manifest.json'
        body=unseal(load_json(path));body['omissions'].append({'reason':'owner change'})
        save_json(path,seal(body))
        self.assertEqual(self.client.get('/api/v1/datasets').status_code,409)

    def test_changed_code_attestation_rejected(self):
        with patch('src.demo.registry.code_binding',return_value={}):
            self.assertEqual(self.client.get('/api/v1/datasets').status_code,409)


@unittest.skipIf(TestClient is None,'Install optional demo dependencies')
class JobSpecBindingTests(unittest.TestCase):
    setUp=APITests.setUp
    payload=APITests.payload
    wait=APITests.wait

    def test_rehashed_job_configuration_rejected(self):
        job=self.client.post('/api/v1/extractions',json=self.payload()).json()['job_id']
        self.assertEqual(self.wait(job)['status'],'COMPLETED')
        path=self.root/'jobs'/job/'spec.json';spec=unseal(load_json(path))
        spec['semantic']=False;save_json(path,seal(spec))
        r=self.client.get('/api/v1/extractions/'+job+'/results')
        self.assertEqual(r.status_code,409);self.assertEqual(r.json()['error'],'JOB_SPEC_INTEGRITY')


if __name__=='__main__':unittest.main()
