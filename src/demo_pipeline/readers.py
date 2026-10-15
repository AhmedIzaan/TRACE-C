"""Isolated, network-denied calls to the existing OCR backends and geometry APIs."""
from dataclasses import replace,asdict
from pathlib import Path
import os,resource,socket,time

from src.ocr.models import OCRPageContext,OCRToken
from src.ocr.regions import DocumentRegion,RegionType,RegionRoute,RegionSource,RegionCrop
from src.ocr.secondary_backend import SecondaryRegionInput
from src.ocr.rendering import RenderMetadata
from src.ocr.artifacts import validate_page_tokens
from src.demo.contracts import DemoError,identifier,bounds


def block_network():
    def denied(*a,**k):raise RuntimeError('OFFLINE_NETWORK_BLOCKED')
    socket.socket.connect=denied;socket.socket.connect_ex=denied;socket.create_connection=denied
    os.environ.update(HF_HUB_OFFLINE='1',PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK='True')


def context(side):
    s=side['source'];p=side['page']
    return OCRPageContext(s['document_id'],s['document_name'],side['page_number'],
        p['page_width_points'],p['page_height_points'],s['document_type'])


def region(side,primary=()):
    x0,y0,x1,y1=side['context']['crop_bbox_pdf'];polygon=((x0,y0),(x1,y0),(x1,y1),(x0,y1))
    kind=RegionType.TABLE_OR_SCHEDULE if side['context']['layout_extent']=='FULL_VECTOR_GRID_VISIBLE' else RegionType.GENERAL_NOTES if side['context_observations'] else RegionType.PLAN_DETAIL_SECTION
    return DocumentRegion(identifier('region-',{'source':side['source'],'page':side['page'],'crop':side['context']['crop_bbox_pdf']}),
        side['source']['document_id'],side['page_number'],kind,RegionRoute.PADDLEOCR_TEXT,polygon,
        RegionSource.TRACE_C_HEURISTIC,None,'REGISTERED_BOUNDED_SOURCE',tuple(t.token_id for t in primary))


class ReaderFactory:
    def __init__(self,kind,side,image,profile,workspace,primary=(),work=None):
        self.kind=kind;self.side=side;self.image=str(image);self.profile=profile;self.workspace=str(workspace);self.primary=primary;self.work=Path(work) if work is not None else None
    def __call__(self):return self
    def run(self):
        block_network()
        # RSS remains parent-polled; model libraries reserve virtual mappings that
        # exceed the old native-only 2-GiB limit. Explicit bounded headroom differs.
        virtual=int(Path('/proc/self/statm').read_text().split()[0])*resource.getpagesize()
        _,hard=resource.getrlimit(resource.RLIMIT_AS);limit=virtual+self.profile.virtual_headroom_mb*1024**2
        if hard!=resource.RLIM_INFINITY:limit=min(limit,hard)
        resource.setrlimit(resource.RLIMIT_AS,(limit,hard))
        resource.setrlimit(resource.RLIMIT_CPU,(self.profile.stage_seconds+self.profile.verification_seconds,)*2)
        render=RenderMetadata.from_dict(self.side['render']);ctx=context(self.side);reg=region(self.side)
        start=time.monotonic()
        if self.kind=='PADDLE_OCR':
            from src.ocr.paddle_backend import PaddleOCRBackend
            os.environ['PADDLE_PDX_CACHE_HOME']=str(Path(self.workspace)/self.profile.paddle_cache)
            backend=PaddleOCRBackend();startup=time.monotonic()-start;before=time.monotonic()
            tiled_stats={}
            if render.pixel_width*render.pixel_height>self.profile.tiled_threshold_pixels:
                if self.work is None:raise DemoError('TILE_WORK_DIRECTORY_REQUIRED')
                result,tiled_stats=tiled_primary(backend,self.side,Path(self.image),self.profile,Path(self.workspace),self.work)
            else:result=backend.process_page(Path(self.image),render,ctx)
            if result.context!=ctx:raise DemoError('PRIMARY_CONTEXT_INVALID')
            if result.status.value=='FAILED':
                message=(result.processing_error or '').lower()
                category='MEMORY' if 'memory' in message or 'bad_alloc' in message else 'COORDINATES' if any(s in message for s in ('polygon','bounds','coordinate')) else 'CONFIDENCE' if 'confidence' in message else 'PAYLOAD' if any(s in message for s in ('schema','payload','rec_polys','rec_scores')) else 'INFERENCE'
                raise DemoError('PRIMARY_READER_'+category+'_FAILED')
            tokens=tuple(replace(t,region_id=reg.region_id,region_type=reg.region_type.value,region_polygon_pdf=reg.polygon_pdf) for t in result.tokens)
            warnings=list(result.warnings);state=result.status.value
            provenance={'engine':backend.method,'engine_version':backend.engine_version,'runtime_versions':backend.runtime_versions,'config':asdict(backend.config)}
        else:
            from src.ocr.doctr_backend import DocTRBackend
            backend=DocTRBackend(model_cache=Path(self.workspace)/self.profile.doctr_cache)
            backend._initialize();startup=time.monotonic()-start;before=time.monotonic()
            crop=RegionCrop(identifier('crop-',{'render':render.render_id,'region':reg.region_id}),reg.region_id,render.render_id,
                Path(self.image),render.image_sha256,0,0,render.pixel_width,render.pixel_height,False)
            request=SecondaryRegionInput(ctx,reg,crop,render);request.validate();result=backend.process_region(request)
            tokens=result.tokens;warnings=list(result.warnings);state='SUCCEEDED' if tokens else 'REVIEW_REQUIRED';provenance=backend.provenance()
        validate_page_tokens(tokens,ctx)
        return {'tokens':[t.to_dict() for t in tokens],'warnings':warnings,'status':state,'provenance':provenance,
            'startup_seconds':startup,'inference_seconds':time.monotonic()-before,'pixels':render.pixel_width*render.pixel_height,
            'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'reader_calls':tiled_stats.get('inference_attempts',1) if self.kind=='PADDLE_OCR' else 1,'network':'BLOCKED',
            'tiling':tiled_stats if self.kind=='PADDLE_OCR' else None}


def raster_bounds(side):
    """Exact PDF extent of the validated integer PNG grid, not a repaired box."""
    r=RenderMetadata.from_dict(side['render'])
    return bounds(r.transform.pixel_to_pdf_polygon(((0,0),(r.pixel_width,0),(r.pixel_width,r.pixel_height),(0,r.pixel_height))))


def tiled_primary(backend,side,image,profile,workspace,work):
    """Existing Phase 2A tiles/seams and fresh sibling checkpoint resumption."""
    from src.ocr.run_tiled_paddleocr import run_tiled_manifest
    from src.ocr.tiling import TileConfig
    from src.ocr.checkpoints import Checkpoints
    from src.demo.contracts import save_json,digest
    from src.structural.router import RunBudget,RoutingPolicy
    from src.ocr.rendering import sha256_file
    work.mkdir(parents=True,exist_ok=True)
    previous=sorted(work.glob('run-*'))
    folder=work/('run-%04d'%(len(previous)+1));folder.mkdir()
    tile_config=TileConfig(tile_width=1280,tile_height=1280,overlap_x=128,overlap_y=128)
    render=RenderMetadata.from_dict(side['render'])
    source=Path(workspace)/side['source']['source_path']
    policy={'source':side['source'],'render':side['render'],'tile_config':asdict(tile_config),'profile':asdict(profile),
        'adapter_sha256':sha256_file(Path(__file__))}
    checkpoints=Checkpoints(folder/'checkpoints',policy,resume=previous[-1]/'checkpoints' if previous else None,
        weight_roots=(Path(workspace)/profile.paddle_cache,))
    budget=RunBudget(RoutingPolicy(max_seconds=profile.stage_seconds,region_seconds=profile.stage_seconds,
        max_regions=profile.max_primary_calls,max_crop_pixels=profile.max_pixels,max_total_pixels=profile.max_primary_pixels))
    admitted=checkpoints.load('primary-crop-admissions') or {'calls':0,'pixels':0}
    checkpoints.save('primary-crop-admissions',admitted,reusable=True)
    class BudgetedBackend:
        def __getattr__(self,name):return getattr(backend,name)
        def process_tile(self,*args,**kwargs):
            if not kwargs.get('is_blank'):
                pixels=kwargs['width']*kwargs['height']
                if admitted['calls']>=profile.max_primary_calls or admitted['pixels']+pixels>profile.max_primary_pixels:raise DemoError('PRIMARY_ADMISSION_BUDGET_EXHAUSTED')
                budget.reserve(pixels)
                admitted['calls']+=1;admitted['pixels']+=pixels
                # Persist before inference; interruption never resets local calls.
                checkpoints.save('primary-crop-admissions',admitted,reusable=True)
            return backend.process_tile(*args,**kwargs)
    meta=folder/'render.json';save_json(meta,side['render'])
    import json
    manifest=folder/'render_manifest.jsonl'
    manifest.write_text(json.dumps({'source_pdf':str(source),'document_id':side['source']['document_id'],
        'document_type':side['source']['document_type'],'render_id':render.render_id,'image_path':str(image),
        'metadata_path':str(meta),'image_sha256':render.image_sha256})+'\n')
    result=run_tiled_manifest(manifest,workspace=Path(workspace),tile_cache=folder/'tiles',backend=BudgetedBackend(),
        tile_config=tile_config,checkpoints=checkpoints)[0]
    return result.result,{**budget.snapshot(),'tile_count':len(result.tiles),'tile_config':asdict(tile_config),
        'durable_checkpoints':True,'admitted_primary_calls':admitted['calls'],'admitted_primary_pixels':admitted['pixels'],'admission_count_kind':'ADMITTED_UPPER_BOUND','resume_source':previous[-1].name if previous else None,
        'tile_token_ids':[t.token_id for _,r in result.tiles for t in r.tokens]}
