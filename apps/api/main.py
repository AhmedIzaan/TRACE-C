"""Localhost evidence-review API. No source uploads, providers or compliance endpoints."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from src.demo.contracts import DemoError
from src.demo.registry import Registry
from src.demo.jobs import Jobs


class ExtractionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    sample_id:str=Field(pattern=r'^sample-[0-9a-f]{24}$',max_length=31)
    sides:list[Literal['geotechnical','structural']]=Field(min_length=1,max_length=2)
    mode:Literal['offline']='offline'
    enable_semantic_discovery:bool=True


def public_sample(m,s):
    return {**s,'sources':{r:{k:v for k,v in m['sources'][r].items() if k!='source_path'} for r in s['sides']},
        'capabilities':{'native_text':True,'existing_evidence_rules':True,'structural_semantic_v2':'structural' in s['sides'],
            'geotechnical_semantic_v2':False,'ocr':False,'gemini':'DISABLED','compliance':False,'cross_document_matching':False}}


def create_app(*,sample_root=None,job_root=None,workspace=None,max_concurrent=1,max_pending=4,timeout=90,launcher=None):
    workspace=Path(workspace or Path(__file__).resolve().parents[2]).resolve()
    sample_root=Path(sample_root or workspace/'outputs/demo_samples')
    job_root=Path(job_root or workspace/'outputs/demo_jobs')
    @asynccontextmanager
    async def lifespan(app):
        # Server-owned configuration only; never taken from HTTP requests.
        registry=Registry(sample_root,workspace)
        app.state.registry=registry
        app.state.jobs=Jobs(registry,job_root,max_concurrent=max_concurrent,max_pending=max_pending,timeout=timeout,launcher=launcher)
        try:yield
        finally:app.state.jobs.close()
    app=FastAPI(title='TRACE-C local evidence review',version='1',lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:3000'],allow_credentials=False,
        allow_methods=['GET','POST'],allow_headers=['Content-Type'])

    @app.middleware('http')
    async def request_limit(request:Request,call_next):
        if request.method=='POST':
            try:
                if int(request.headers.get('content-length','0'))>4096:return JSONResponse({'error':'REQUEST_TOO_LARGE'},status_code=413)
            except ValueError:return JSONResponse({'error':'INVALID_CONTENT_LENGTH'},status_code=400)
            # Count streamed bytes too; Content-Length is not an admission guarantee.
            body=bytearray()
            async for part in request.stream():
                body.extend(part)
                if len(body)>4096:return JSONResponse({'error':'REQUEST_TOO_LARGE'},status_code=413)
            request._body=bytes(body)
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request,error):
        return JSONResponse({'error':'INVALID_REQUEST'},status_code=422)

    @app.exception_handler(DemoError)
    async def demo_error(request,error):
        code=str(error)
        status=404 if code in {'UNKNOWN_DATASET','UNKNOWN_SAMPLE','UNKNOWN_JOB','SIDE_UNAVAILABLE'} else 429 if code=='QUEUE_FULL' else 409
        return JSONResponse({'error':code},status_code=status)

    @app.exception_handler(Exception)
    async def unexpected(request,error):
        return JSONResponse({'error':'LOCAL_OPERATION_FAILED'},status_code=500)

    @app.get('/api/v1/datasets')
    def datasets(request:Request):
        result=[]
        for name in request.app.state.registry.datasets:
            _,m=request.app.state.registry.dataset(name)
            result.append({'dataset_id':name,'project_id':m['project_id'],'sample_count':len(m['samples']),
                'validation_status':'SOURCE_GEOMETRY_IMAGE_VALIDATED','semantic_pairing':'HUMAN_REVIEW_REQUIRED'})
        return {'datasets':result}

    @app.get('/api/v1/datasets/{dataset_id}/samples')
    def samples(dataset_id:str,request:Request):
        _,m=request.app.state.registry.dataset(dataset_id)
        return {'samples':[public_sample(m,s) for s in m['samples']]}

    @app.get('/api/v1/samples/{sample_id}')
    def sample(sample_id:str,request:Request):
        _,m,s=request.app.state.registry.sample(sample_id);return public_sample(m,s)

    @app.get('/api/v1/samples/{sample_id}/preview')
    def preview(sample_id:str,request:Request,side:Literal['geotechnical','structural']=Query(...)):
        data,h=request.app.state.registry.preview(sample_id,side)
        return Response(content=data,media_type='image/png',headers={'ETag':'"'+h+'"',
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    @app.post('/api/v1/extractions',status_code=202)
    def extract(body:ExtractionRequest,request:Request):
        return request.app.state.jobs.submit(body.sample_id,body.sides,body.enable_semantic_discovery)

    @app.get('/api/v1/extractions/{job_id}')
    def status(job_id:str,request:Request):return request.app.state.jobs.status(job_id)

    @app.get('/api/v1/extractions/{job_id}/results')
    def results(job_id:str,request:Request):return request.app.state.jobs.results(job_id)

    @app.post('/api/v1/extractions/{job_id}/cancel')
    def cancel(job_id:str,request:Request):return request.app.state.jobs.cancel(job_id)
    return app


app=create_app()
