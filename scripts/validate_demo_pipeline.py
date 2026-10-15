#!/usr/bin/env python3
"""Explicit local model evaluation of an admitted campaign. No cloud execution."""
import argparse,json,time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sample-root',type=Path,default=Path('outputs/demo_samples_curated_02'))
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--paddle-cache',default='outputs/paddlex_cache')
    p.add_argument('--doctr-cache',default='outputs/doctr_cache')
    p.add_argument('--diagnostic-trace',action='store_true')
    a=p.parse_args(argv)
    if a.output.exists():p.error('A fresh output directory is required; historical evaluations are preserved')
    from fastapi.testclient import TestClient
    from src.demo_pipeline.api import create_app
    from src.demo_pipeline.contracts import Profile,code_binding
    from src.demo.contracts import save_json,seal,digest
    from src.ocr.rendering import sha256_file
    a.output.mkdir(parents=True,mode=0o700);started=time.monotonic()
    profile=Profile(diagnostic_ocr=a.diagnostic_trace,paddle_cache=a.paddle_cache,doctr_cache=a.doctr_cache)
    app=create_app(sample_root=a.sample_root,job_root=a.output/'jobs',profile=profile)
    rows=[]
    with TestClient(app) as client:
        datasets=client.get('/api/v1/datasets');datasets.raise_for_status()
        save_json(a.output/'datasets.json',datasets.json())
        for dataset in datasets.json()['datasets']:
            samples=client.get('/api/v1/datasets/'+dataset['dataset_id']+'/samples');samples.raise_for_status()
            for sample in samples.json()['samples']:
                sample_id=sample['sample_id'];tick=time.monotonic();previews={}
                for role,side in sample['sides'].items():
                    preview=client.get('/api/v1/samples/'+sample_id+'/preview',params={'side':role});preview.raise_for_status()
                    import hashlib
                    previews[role]=hashlib.sha256(preview.content).hexdigest()==side['png_sha256']
                submitted=client.post('/api/v1/extractions',json={'sample_id':sample_id});submitted.raise_for_status();job=submitted.json()['job_id']
                deadline=time.monotonic()+320
                while time.monotonic()<deadline:
                    response=client.get('/api/v1/extractions/'+job);response.raise_for_status();state=response.json()
                    if state['status'] in {'COMPLETED','PARTIAL','FAILED','CANCELLED'}:break
                    time.sleep(.25)
                row={'dataset':dataset['dataset_id'],'sample_id':sample_id,'job_id':job,'state':state,'previews_valid':previews,'elapsed_seconds':time.monotonic()-tick}
                result=client.get('/api/v1/extractions/'+job+'/results');row['results_http_status']=result.status_code
                if result.status_code==200:
                    body=result.json();save_json(a.output/(sample_id+'.json'),body)
                    row['sides']={}
                    for role,side in body['sides'].items():
                        source=sample['sides'][role]['source'];page=sample['sides'][role]['page']
                        citations=all(t['document_sha256']==source['document_sha256'] and t['document_id']==source['document_id'] and t['page_number']==page['page_number'] and t['coordinate_frame']=='ROTATED_PAGE_POINTS'
                            and all(0<=x<=page['page_width_points'] and 0<=y<=page['page_height_points'] for x,y in t['polygon_pdf']) for t in side['tokens'])
                        row['sides'][role]={'source_sha256':source['document_sha256'],'page':page,'crop_bbox_pdf':side['crop_bbox_pdf'],'png_sha256':side['crop_sha256'],
                            'source_citations_valid':citations,'native_tokens':len(side['native_token_ids']),'primary_tokens':len(side['primary_observations']),
                            'secondary_tokens':len(side['secondary_observations']),'evidence_v1':len(side['evidence_v1']),
                            'evidence_statuses':{s:sum(e['status']==s for e in side['evidence_v1']) for s in ('FOUND','AMBIGUOUS','ABSTAIN')},
                            'semantic_v2':len(side['semantic_v2']) if side['semantic_v2'] is not None else None,'comparisons':len(side['reader_comparisons']),
                            'review_actions':{s:sum(c['review_action']==s for c in side['reader_comparisons']) for s in ('KEEP_PRIMARY','REVIEW','ABSTAIN')},
                            'metrics':side['metrics'],'stages':side['stages'],'cloud_requests':body['cloud_requests']}
                    before={str(p):sha256_file(p) for p in (a.output/'jobs'/job/'inference').rglob('*') if p.is_file()}
                    repeat=client.post('/api/v1/extractions',json={'sample_id':sample_id});again=client.get('/api/v1/extractions/'+job+'/results')
                    after={str(p):sha256_file(p) for p in (a.output/'jobs'/job/'inference').rglob('*') if p.is_file()}
                    row['repeated_submission_reused']=repeat.status_code==202 and repeat.json().get('reused') is True
                    row['result_replay_identical']=again.status_code==200 and digest(again.json())==digest(body)
                    row['inference_artifacts_unchanged_on_replay']=before==after
                else:row['result_error']=result.json()
                rows.append(row);save_json(a.output/'evaluation.json',seal({'profile':profile.__dict__,'code':code_binding(),'rows':rows,'elapsed_seconds':time.monotonic()-started,'cloud_requests':0}))
                print(json.dumps({'dataset':row['dataset'],'sample_id':sample_id,'status':state['status'],'results_http':row['results_http_status'],'seconds':row['elapsed_seconds']}),flush=True)
    return 0 if len(rows)==5 and all(r['results_http_status']==200 and r['state']['status'] in {'COMPLETED','PARTIAL'} and r.get('sides') for r in rows) else 1
if __name__=='__main__':raise SystemExit(main())
