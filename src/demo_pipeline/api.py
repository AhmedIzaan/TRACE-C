"""Extend the existing FastAPI application with a server-owned curated pipeline."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
import argparse

from fastapi import Request
from pydantic import BaseModel,ConfigDict,Field
from apps.api.main import create_app as native_app
from .admission import CuratedRegistry
from .jobs import Jobs
from .contracts import Profile
from .visual import VisualService


class ExtractionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    sample_id:str=Field(pattern=r'^curated-sample-[0-9a-f]{24}$',max_length=39)


def public_sample(m,s):
    return {**s,'sources':{r:{k:v for k,v in m['sources'][r].items() if k!='source_path'} for r in s['sides']},
        'capabilities':{'profile':'TRACE_C_COMPLETE_SAMPLE_V1','native_text':True,'bounded_paddle':True,'independent_doctr':True,
            'structural_semantic_v2':'structural' in s['sides'],'geotechnical_semantic_v2':False,
            'gemini':'EXACT_CROP_AUTHORIZATION_REQUIRED','cross_document_matching':False,'compliance':False}}


def create_app(*,sample_root=None,job_root=None,workspace=None,profile=None,visual_service=None,launcher=None,max_pending=4):
    workspace=Path(workspace or Path(__file__).resolve().parents[2]).resolve()
    sample_root=Path(sample_root or workspace/'outputs/demo_samples_curated_02')
    job_root=Path(job_root or workspace/'outputs/demo_pipeline_jobs')
    # Legacy roots retain the original factory, contracts and native-only behavior.
    if not (sample_root/'campaign.json').is_file():
        return native_app(sample_root=sample_root,job_root=job_root,workspace=workspace,launcher=launcher,max_pending=max_pending)
    app=native_app(sample_root=sample_root,job_root=job_root,workspace=workspace)
    @asynccontextmanager
    async def lifespan(app):
        registry=CuratedRegistry(sample_root,workspace)
        app.state.registry=registry
        app.state.jobs=Jobs(registry,job_root,profile=profile or Profile(),visual_service=visual_service or VisualService(),launcher=launcher,max_pending=max_pending)
        try:yield
        finally:app.state.jobs.close()
    app.router.lifespan_context=lifespan
    replaced={('/api/v1/extractions','POST'),('/api/v1/datasets/{dataset_id}/samples','GET'),('/api/v1/samples/{sample_id}','GET')}
    app.router.routes[:]=[r for r in app.router.routes if not any((getattr(r,'path',''),method) in replaced for method in getattr(r,'methods',()))]
    @app.get('/api/v1/datasets/{dataset_id}/samples')
    def samples(dataset_id:str,request:Request):
        _,m=request.app.state.registry.dataset(dataset_id)
        return {'samples':[public_sample(m,s) for s in m['samples']]}
    @app.get('/api/v1/samples/{sample_id}')
    def sample(sample_id:str,request:Request):
        _,m,s=request.app.state.registry.sample(sample_id);return public_sample(m,s)
    @app.post('/api/v1/extractions',status_code=202)
    def extract(body:ExtractionRequest,request:Request):return request.app.state.jobs.submit(body.sample_id)
    @app.post('/api/v1/extractions/{job_id}/resume',status_code=202)
    def resume(job_id:str,request:Request):return request.app.state.jobs.resume(job_id)
    return app


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sample-root',type=Path,default=Path('outputs/demo_samples_curated_02'))
    p.add_argument('--job-root',type=Path,default=Path('outputs/demo_pipeline_jobs'))
    p.add_argument('--diagnostic-trace',action='store_true',help='Server-only diagnostic OCR on eligible native crops; never a browser model selector')
    a=p.parse_args(argv)
    import uvicorn
    uvicorn.run(create_app(sample_root=a.sample_root,job_root=a.job_root,profile=Profile(diagnostic_ocr=a.diagnostic_trace)),
        host='127.0.0.1',port=8000,workers=1,access_log=False)
if __name__=='__main__':main()
