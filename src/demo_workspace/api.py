"""Localhost workspace: bounded jobs and protected operator-owned provider policy."""
import argparse
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import Request
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from src.demo_pipeline.api import create_app as pipeline_app
from src.demo_pipeline.contracts import Profile
from src.demo_pipeline.visual import VisualService
from src.demo_pipeline.api import ExtractionRequest
from src.demo_pipeline.admission import CuratedRegistry
from .execution import WorkspaceJobs, JournalVisualService
from .operator_policy import load_visual_service
from .source_pages import SourcePages
from src.demo.contracts import DemoError
from .archive import Archive, public


def create_app(*, archive_root=None, visual_service=None, visual_policy=None, **kwargs):
    service = visual_service or VisualService()
    app = pipeline_app(visual_service=service, **kwargs)
    # Next.js advertises the numeric loopback URL; support both exact local origins.
    # Do not broaden access to other ports, LAN hosts, or arbitrary origins.
    for middleware in app.user_middleware:
        if middleware.cls is CORSMiddleware:
            middleware.kwargs['allow_origins'] = [
                'http://localhost:3000', 'http://127.0.0.1:3000']
    pages = SourcePages()
    workspace = Path(kwargs.get('workspace') or Path(__file__).resolve().parents[2])
    archive = Path(archive_root) if archive_root is not None else workspace/'outputs/demo_pipeline_validation_03/jobs'

    sample_root = Path(kwargs.get('sample_root') or workspace / 'outputs/demo_samples_curated_02')
    if (sample_root / 'campaign.json').is_file():
        @asynccontextmanager
        async def lifespan(app):
            registry = CuratedRegistry(sample_root, workspace)
            # The owner-approved local policy is source/crop bound. Loading it
            # automatically avoids any confirmation step during extraction;
            # new or changed documents are never enrolled implicitly.
            default_policy = workspace / 'outputs/demo_workspace_gemini_policy.json'
            policy = visual_policy or (default_policy if visual_service is None and default_policy.exists() else None)
            configured = load_visual_service(policy, registry) if policy else service
            app.state.registry = registry
            app.state.jobs = WorkspaceJobs(registry,
                kwargs.get('job_root') or workspace / 'outputs/demo_frontend_jobs',
                profile=kwargs.get('profile') or Profile(),
                visual_service=JournalVisualService(configured),
                launcher=kwargs.get('launcher'), max_pending=kwargs.get('max_pending', 4))
            try:
                yield
            finally:
                app.state.jobs.close()
        app.router.lifespan_context = lifespan
        app.router.routes[:] = [r for r in app.router.routes if not
            (getattr(r, 'path', '') == '/api/v1/extractions' and 'POST' in getattr(r, 'methods', ()))]

        @app.post('/api/v1/extractions', status_code=202)
        def extract(body: ExtractionRequest, request: Request,
                    execution: Literal['idempotent', 'new_attempt'] = 'idempotent'):
            jobs = request.app.state.jobs
            return jobs.new_attempt(body.sample_id) if execution == 'new_attempt' else jobs.submit(body.sample_id)

    # Sanitize private path fields in JSON responses, including inherited routes.
    @app.middleware('http')
    async def private_metadata(request, call_next):
        response = await call_next(request)
        if response.headers.get('content-type', '').startswith('application/json'):
            import json
            from fastapi.responses import JSONResponse
            content = b''.join([chunk async for chunk in response.body_iterator])
            return JSONResponse(public(json.loads(content)), status_code=response.status_code,
                headers={k: v for k, v in response.headers.items() if k.lower() not in ('content-length', 'content-type')})
        return response

    @app.get('/api/v1/samples/{sample_id}/source-page')
    def source_page(sample_id: str, request: Request):
        if request.query_params: raise DemoError('INVALID_PREVIEW_REQUEST')
        meta, _ = pages.get(request.app.state.registry, sample_id)
        return {**meta, 'image_url': f'/api/v1/samples/{sample_id}/source-page/image'}

    @app.get('/api/v1/samples/{sample_id}/source-page/image')
    def source_image(sample_id: str, request: Request):
        if request.query_params: raise DemoError('INVALID_PREVIEW_REQUEST')
        meta, image = pages.get(request.app.state.registry, sample_id)
        return Response(image, media_type='image/png', headers={'Cache-Control':'no-store',
            'ETag':'"'+meta['image_sha256']+'"', 'X-Content-Type-Options':'nosniff'})

    @app.get('/api/v1/workspace/jobs')
    def jobs(request: Request):
        current = [public(request.app.state.jobs.status(j)) for j in sorted(request.app.state.jobs.known)]
        past = Archive(archive, request.app.state.registry).listing()
        known = {j['job_id'] for j in current}
        return {'jobs': current + [j for j in past if j['job_id'] not in known]}

    @app.get('/api/v1/workspace/history/{job_id}/results')
    def history(job_id: str, request: Request):
        return Archive(archive, request.app.state.registry).results(job_id)

    return app


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--sample-root', type=Path, default=Path('outputs/demo_samples_curated_02'))
    p.add_argument('--job-root', type=Path, default=Path('outputs/demo_frontend_jobs'))
    p.add_argument('--archive-root', type=Path, default=Path('outputs/demo_pipeline_validation_03/jobs'))
    p.add_argument('--diagnostic-trace', action='store_true',
        help='Operator-owned bounded reader trace; reliable native evidence retains precedence')
    p.add_argument('--visual-policy', type=Path,
        help='Protected, already approved exact-crop LIVE consent file; never grants consent itself')
    a = p.parse_args()
    import uvicorn
    uvicorn.run(create_app(sample_root=a.sample_root, job_root=a.job_root, archive_root=a.archive_root, profile=Profile(diagnostic_ocr=a.diagnostic_trace),
        visual_policy=a.visual_policy),
        host='127.0.0.1', port=8000, access_log=False)

if __name__ == '__main__': main()
