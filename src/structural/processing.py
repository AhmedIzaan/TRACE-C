"""Thin routing orchestration around existing native, render, crop and tile services."""
from copy import deepcopy
from dataclasses import asdict, replace
import hashlib
import json
import math
import os
from pathlib import Path

from src.extraction.baseline_candidate_extractor import classify_page, detect_sheet, normalize_text
from src.ocr.artifacts import native_tokens, token_record, validate_page_tokens
from src.ocr.checkpoints import CheckpointError, TileCheckpointSession, _durable_write, _check_path
from src.ocr.models import OCRPageStatus, OCRToken
from src.ocr.regions import DocumentRegion, RegionRoute, RegionSource, RegionType, crop_region
from src.ocr.rendering import sha256_file, region_pixel_geometry
from src.ocr.selection import NativeTextSignals, decide_ocr
from src.ocr.run_tiled_paddleocr import _page_result
from src.ocr.stitching import reread_seams
from src.ocr.tiling import TileMetadata, build_tiles, deduplicate_tokens
from .diagnostics import canonical, identity
from .profiler import profile_page, polygon
from .router import BudgetExceeded, route_page
from .resources import bounded_call, Factory, rss


class Profiler:
    def __init__(self,config):
        self.source,self.policy,self.selection,self.context=config
    def profile(self,path,page_number):
        import pymupdf as fitz
        with fitz.open(path) as doc:
            page=doc[page_number-1]
            context=replace(self.context,sheet=detect_sheet(page) or None)
            profile=profile_page(page,{**self.source,'sheet':context.sheet},self.policy,self.selection)
            tokens=native_tokens(page,context)
            validate_page_tokens(tokens,context)
            return {'profile':profile,'native':[t.to_dict() for t in tokens]}


def envelope(payload):
    return {'body':payload,'sha256':hashlib.sha256(canonical(payload).encode()).hexdigest()}


def read_artifact(path):
    _check_path(path)
    try:
        value=json.loads(path.read_text())
        if envelope(value['body'])['sha256']!=value['sha256']:
            raise ValueError('hash')
        return value['body']
    except (OSError,ValueError,TypeError,KeyError) as error:
        raise CheckpointError('Routing artifact missing or corrupted') from error


def save_artifact(path,payload):
    _check_path(path)
    _durable_write(path,canonical(envelope(payload)))


def routing_path(stages,page_number):
    return stages / 'routing' / f'page-{page_number}.json'


def validate_resume_routing(previous,current,source_page):
    path=routing_path(previous,source_page)
    payload=read_artifact(path)
    save_artifact(routing_path(current,source_page),payload)
    return payload


def process_page(page,path,item,context,row,*,config,policy,budget,stages,cache,
                 backend_factory,checkpoints,route_checkpoints,resume_from,permitted,force):
    source={k:row[k] for k in ('project_id','document_id','document_sha256','source_path','coordinate_frame')}
    source['sheet']=context.sheet
    # Native observations do not depend on raster/vector profiling completing.
    context=replace(context,sheet=detect_sheet(page) or None)
    row['sheet']=context.sheet or ''
    source['sheet']=context.sheet
    observations=native_tokens(page,context)
    validate_page_tokens(observations,context)
    signals=NativeTextSignals.from_text(normalize_text(page.get_text('text',sort=True)))
    native_decision=decide_ocr(signals,config.selection)
    profiling_error=None
    try:
        profiled,_=bounded_call(Factory('profile',(source,policy,config.selection,context)),
            'profile',(path,context.page_number),{},budget)
        profile=profiled['profile']
        context=replace(context,sheet=profile['source']['sheet'])
        row['sheet']=context.sheet or ''
    except CheckpointError:
        raise
    except Exception as error:
        profiling_error=str(error) if isinstance(error,BudgetExceeded) else 'PROFILE_COMPONENT_FAILED:'+type(error).__name__
        profile={'schema_version':1,'source':{**source,'page_number':context.page_number},
            'page_width_points':context.page_width_points,'page_height_points':context.page_height_points,
            'native_text_reliable':native_decision.native_text_reliable,'native_signals':{'native_text_chars':signals.native_text_chars},
            'regions':[{'region_id':identity('profile-unavailable-',{**source,'page_number':context.page_number,
                    'page_size':[context.page_width_points,context.page_height_points]}),'source':{**source,'page_number':context.page_number},
                'bbox_pdf':[0,0,context.page_width_points,context.page_height_points],
                'polygon_pdf':polygon([0,0,context.page_width_points,context.page_height_points]),
                'origin':'PROFILE_LIMIT','region_type':'UNKNOWN','signals':{},'reason_codes':[profiling_error]}]}
        permitted=False
    plan=route_page(profile,policy,force=force,permitted=permitted)
    plan_id=identity('route-plan-',plan)
    destination=routing_path(stages,context.page_number)
    key=f'route-page:{context.document_name}:{context.page_number}'
    restored=route_checkpoints.load(key,context={'plan_id':plan_id})
    if restored is not None:
        previous=read_artifact(routing_path(resume_from / 'ocr_stages',context.page_number))
        if previous['plan']!=restored['plan'] or previous['plan_id']!=plan_id:
            raise CheckpointError('Routing artifact disagrees with source-bound checkpoint')
    payload={'plan_id':plan_id,'plan':plan,'regions':deepcopy(plan['regions']),
             'status':'INCOMPLETE','resources':budget.snapshot(),
             'native_extraction':{'status':'PROCESSED','token_count':len(observations),
                 'native_text_reliable':native_decision.native_text_reliable},
             'profiling':{'status':'FAILED' if profiling_error else 'PROCESSED','error':profiling_error}}
    save_artifact(destination,payload)
    route_checkpoints.save(key,{'plan':plan},reusable=True,context={'plan_id':plan_id})
    native=[]
    if profile['native_text_reliable']:
        tokens=observations
        validate_page_tokens(tokens,context)
        native=[token_record(t,row) for t in tokens]
    elif profile['native_signals']['native_text_chars']:
        native=[token_record(t,row,hypothesis_role='NATIVE_FALLBACK',decision={'review_action':'REVIEW'})
                for t in observations]
    for r in payload['regions']:
        if r['methods']==['NATIVE_TEXT']:
            r['processing_status']='PROCESSED' if native else 'UNRESOLVED'
            r['attempts']=[{'method':'NATIVE_TEXT','status':r['processing_status'],'reason_code':'EMBEDDED_TEXT_OBSERVED'}]
        elif r['methods']==['TABLE_TOPOLOGY']:
            r['processing_status']='DEFERRED'
            r['reason_codes']=r['reason_codes']+['TOPOLOGY_REQUIRES_CHECKED_SOURCE_TOKENS']
    for r in payload['regions']:
        if r['origin']=='NATIVE_LAYOUT':
            box=r['bbox_pdf']
            r['source_token_ids']=[t['token_id'] for t in native if any(
                box[0]<=x<=box[2] and box[1]<=y<=box[3] for x,y in t['polygon_pdf'])]
    targets=[r for r in payload['regions'] if 'PRIMARY_OCR' in r['methods']]
    topology_targets=[r for r in payload['regions'] if r['methods']==['TABLE_TOPOLOGY'] and config.enable_tables]
    render_record=primary=None
    results=[]
    session=None
    try:
        if targets or topology_targets:
            # One checked page observation remains bound to one raster. Build a
            # deterministic bounded union of padded selected regions. Disjoint work
            # exceeding that union budget stays explicitly deferred, never clipped.
            render_box=None
            admitted=[]
            for r in targets+topology_targets:
                box=r['bbox_pdf']
                pad=policy.context_padding_points
                padded=[max(0,box[0]-pad),max(0,box[1]-pad),
                    min(context.page_width_points,box[2]+pad),min(context.page_height_points,box[3]+pad)]
                candidate=padded if render_box is None else [min(render_box[0],padded[0]),min(render_box[1],padded[1]),
                    max(render_box[2],padded[2]),max(render_box[3],padded[3])]
                _,_,w,h=region_pixel_geometry(candidate,config.render.dpi)
                estimated=w*h
                if (estimated>min(policy.max_render_pixels,config.render.max_pixel_count)
                        or budget.pixels+budget.rendered_pixels+estimated>policy.max_total_pixels):
                    r['processing_status']='DEFERRED'
                    r['reason_codes']=r['reason_codes']+['RENDER_PIXEL_BUDGET_EXHAUSTED']
                    continue
                render_box=candidate
                admitted.append(r['region_id'])
            targets=[r for r in targets if r['region_id'] in admitted]
            topology_targets=[r for r in topology_targets if r['region_id'] in admitted]
            if render_box is None:
                raise BudgetExceeded('RENDER_PIXEL_BUDGET_EXHAUSTED')
            if budget.calls>=policy.max_regions:
                raise BudgetExceeded('REGION_COUNT_BUDGET_EXHAUSTED')
            if budget.remaining<=0:
                raise BudgetExceeded('RUNTIME_BUDGET_EXHAUSTED')
            _,_,w,h=region_pixel_geometry(render_box,config.render.dpi)
            estimated=w*h
            if rss(os.getpid())+estimated*12>policy.max_memory_mb*1024**2:
                raise BudgetExceeded('MEMORY_RASTER_BUDGET_EXHAUSTED')
            rendered,_=bounded_call(Factory('render',None),'render',
                (path,context.page_number,cache/'renders'),
                {'config':config.render,'source_label':item.source_path,'clip_bbox_pdf':render_box},budget)
            render=rendered.metadata
            if render.document_sha256!=item.document_sha256:
                raise CheckpointError('Source PDF changed before routed processing')
            budget.rendered_pixels+=render.pixel_width*render.pixel_height
            render_record={'render_id':render.render_id,'source_pdf':str(path),
                'document_id':item.document_id,'document_type':item.document_type,
                'document_sha256':item.document_sha256,'page_number':context.page_number,
                'sheet':context.sheet,'split':'DEVELOPMENT','image_path':str(rendered.image_path.resolve()),
                'metadata_path':str(rendered.metadata_path.resolve()),'image_sha256':render.image_sha256}
            row['render_id']=render.render_id
            for r in topology_targets:
                try:
                    box=r['bbox_pdf']
                    pad=policy.context_padding_points
                    padded=[max(0,box[0]-pad),max(0,box[1]-pad),min(context.page_width_points,box[2]+pad),min(context.page_height_points,box[3]+pad)]
                    pixels=math.ceil((padded[2]-padded[0])*config.render.dpi/72)*math.ceil((padded[3]-padded[1])*config.render.dpi/72)
                    if pixels>policy.max_crop_pixels:
                        raise BudgetExceeded('CROP_PIXEL_BUDGET_EXHAUSTED')
                    region=DocumentRegion(r['region_id'],context.document_id,context.page_number,
                        RegionType.TABLE_OR_SCHEDULE,RegionRoute.PP_STRUCTURE_TABLE,tuple(map(tuple,polygon(padded))),
                        RegionSource.TRACE_C_RULED_GRID,None,None,())
                    crop=crop_region(rendered.image_path,render,region,cache/'routing_crops'/render.render_id)
                    binding={'plan_id':plan_id,'render_id':render.render_id,'crop':{**asdict(crop),'image_path':str(crop.image_path)}}
                    key=f'topology:{context.document_id}:{context.page_number}:{r["region_id"]}'
                    observation=route_checkpoints.load(key,context=binding)
                    if observation is None:
                        budget.reserve(crop.width*crop.height,kind='TABLE_TOPOLOGY')
                        observation,_=bounded_call(Factory('topology',None),'probe',
                            (crop.image_path,render.transform,region),{'pixel_offset':(crop.x,crop.y),'max_pixels':policy.max_crop_pixels},budget)
                    route_checkpoints.save(key,observation,reusable=True,context=binding)
                    r['topology']=observation
                    r['processing_status']='PROCESSED' if observation['cells'] else 'UNRESOLVED'
                    r['attempts'].append({'method':'TABLE_TOPOLOGY','status':r['processing_status'],'warnings':observation['warnings']})
                except Exception as error:
                    if isinstance(error,CheckpointError):
                        raise
                    r['processing_status']='DEFERRED' if isinstance(error,BudgetExceeded) else 'FAILED'
                    r['reason_codes']=r['reason_codes']+[str(error)]
                    r['attempts'].append({'method':'TABLE_TOPOLOGY','status':r['processing_status'],'error':str(error)})
            backend=backend_factory() if targets else None
            crops=[]
            for index,r in enumerate(targets):
                points=[render.transform.pdf_to_pixel_point(p) for p in r['polygon_pdf']]
                pixel_count=(math.ceil(max(p[0] for p in points))-math.floor(min(p[0] for p in points)))*(math.ceil(max(p[1] for p in points))-math.floor(min(p[1] for p in points)))
                if r['origin']=='FULL_PAGE_FALLBACK' and pixel_count>policy.max_crop_pixels:
                    tiled=build_tiles(rendered.image_path,render,cache/'tiles'/render.render_id/config.tiles.config_id,config.tiles)
                    for tile in tiled.tiles:
                        from src.ocr.regions import RegionCrop
                        crop=RegionCrop(tile.tile_id,r['region_id'],render.render_id,tiled.image_path(tile),
                            tile.image_sha256,tile.x,tile.y,tile.width,tile.height,False)
                        if tile.width*tile.height>policy.max_crop_pixels:
                            r['reason_codes']=r['reason_codes']+['CROP_PIXEL_BUDGET_EXHAUSTED']
                            r['processing_status']='DEFERRED'
                        else:
                            r.setdefault('crops',[]).append({'crop_id':crop.crop_id,'image_sha256':crop.image_sha256,
                                'offset_pixels':[crop.x,crop.y],'size_pixels':[crop.width,crop.height],'render_id':render.render_id,'tile_id':tile.tile_id})
                            crops.append((r,crop,tile))
                    continue
                if pixel_count>policy.max_crop_pixels:
                    r['processing_status']='DEFERRED'
                    r['reason_codes']=r['reason_codes']+['CROP_PIXEL_BUDGET_EXHAUSTED']
                    continue
                region=DocumentRegion(r['region_id'],context.document_id,context.page_number,
                    RegionType.OTHER_TEXT,RegionRoute.PADDLEOCR_TEXT,tuple(map(tuple,r['polygon_pdf'])),
                    RegionSource.TRACE_C_HEURISTIC,None,None,())
                crop=crop_region(rendered.image_path,render,region,cache/'routing_crops'/render.render_id)
                tile=TileMetadata(1,identity('tile-route-',[plan_id,r['region_id'],crop.image_sha256]),
                    render.render_id,config.tiles.config_id,index,0,crop.x,crop.y,crop.width,crop.height,
                    render.pixel_width,render.pixel_height,crop.image_path.name,crop.image_sha256,render.ink_fraction,render.is_blank)
                # Existing transform round trips; source polygon includes full padded context.
                for point in r['polygon_pdf']:
                    back=render.transform.pixel_to_pdf_point(render.transform.pdf_to_pixel_point(point))
                    if max(abs(a-b) for a,b in zip(point,back))>1e-6:
                        raise ValueError('Routing coordinate round trip failed')
                r['crop']={'crop_id':crop.crop_id,'image_sha256':crop.image_sha256,
                           'offset_pixels':[crop.x,crop.y],'size_pixels':[crop.width,crop.height],
                           'render_id':render.render_id,'tile_id':tile.tile_id}
                crops.append((r,crop,tile))
            if crops:
                session=TileCheckpointSession(checkpoints,backend,render=render,context=context,
                    tiles=[t for _,_,t in crops],tile_config=config.tiles,source_path=path,
                    image_path=rendered.image_path,selected_boxes_pdf=[r['bbox_pdf'] for r,_,_ in crops])
                for r,crop,tile in crops:
                    try:
                        prior_calls=budget.inference_calls
                        result=session.process_tile(crop.image_path,render,context,
                            tile_id=tile.tile_id,tile_sha256=tile.image_sha256,x=tile.x,y=tile.y,
                            width=tile.width,height=tile.height,is_blank=tile.is_blank)
                        results.append((tile,result))
                        r['processing_status']='FAILED' if result.status==OCRPageStatus.FAILED else 'PARTIAL' if result.status==OCRPageStatus.PARTIAL else 'PROCESSED' if result.tokens else 'UNRESOLVED'
                        r['source_token_ids']=sorted(set(r.get('source_token_ids',[])+[t.token_id for t in result.tokens]))
                        if not result.tokens:
                            r['reason_codes']=r['reason_codes']+['NO_TEXT_OBSERVED_TEXT_PRESENCE_UNKNOWN']
                        r['attempts'].append({'method':'PRIMARY_OCR','status':r['processing_status'],
                                             'checkpoint_reused':budget.inference_calls==prior_calls,
                                             'warnings':list(result.warnings),'error':result.processing_error})
                    except BudgetExceeded as error:
                        r['processing_status']='DEFERRED'
                        r['reason_codes']=r['reason_codes']+[str(error)]
                        r['attempts'].append({'method':'PRIMARY_OCR','status':'DEFERRED','reason_code':str(error)})
                        session.defer(tile)
                    payload['resources']=budget.snapshot()
                    save_artifact(destination,payload)
                stitched=reread_seams((t for _,result in results for t in result.tokens),
                    image_path=rendered.image_path,render=render,context=context,backend=session,
                    cache_dir=cache/render.render_id/'seam_rereads')
                payload['seam_repair']={'unresolved_token_ids':[t.token_id for t in stitched if t.reading_warnings],
                    'warnings':sorted({w for t in stitched for w in t.reading_warnings})}
                dedup=deduplicate_tokens(stitched,config.tiles)
                result=_page_result(backend,context,results,dedup)
                session.finish()
                primary={**result.to_dict(),'render_id':render.render_id}
    except BudgetExceeded as error:
        for r in targets+topology_targets:
            if r['processing_status'] in ('PENDING','DEFERRED'):
                r['processing_status']='DEFERRED'
                r['reason_codes']=r['reason_codes']+[str(error)]
    except CheckpointError:
        raise
    except Exception as error:
        row['processing_error']=f'{type(error).__name__}:{error}'
        for r in targets:
            if r['processing_status']=='PENDING':
                r['processing_status']='FAILED'
                r['reason_codes']=r['reason_codes']+['PROCESSING_COMPONENT_FAILED']
                r['attempts'].append({'method':'PRIMARY_OCR','status':'FAILED','error':row['processing_error']})
    except (KeyboardInterrupt,SystemExit):
        if session is not None:
            session.record('INTERRUPTED')
        payload['status']='INTERRUPTED'
        payload['resources']=budget.snapshot()
        save_artifact(destination,payload)
        raise
    for r in targets:
        if any(a['status']!='PROCESSED' for a in r['attempts']):
            r['processing_status']='INCOMPLETE'
    fallback=next((r for r in payload['regions'] if r['origin']=='FULL_PAGE_FALLBACK'),None)
    if fallback is not None and fallback['processing_status']=='PROCESSED' and all(
            a['status']=='PROCESSED' for a in fallback['attempts']):
        for r in payload['regions']:
            if 'COVERED_BY_FULL_PAGE_ATTEMPT' in r['reason_codes']:
                r['processing_status']='COVERED_BY_FALLBACK'
    payload['status']='INCOMPLETE' if any(r['processing_status'] not in ('PROCESSED','COVERED_BY_FALLBACK') for r in payload['regions']) else 'PROCESSED_FOR_PLANNED_REGIONS'
    payload['resources']=budget.snapshot()
    save_artifact(destination,payload)
    row.update(native_text_reliable=profile['native_text_reliable'],ocr_required=bool(targets),
        ocr_applied=primary is not None and primary['status']!='FAILED',needs_ocr=payload['status']=='INCOMPLETE',
        native_text_chars=profile['native_signals']['native_text_chars'],
        extracted_text_chars=sum(len(t['text']) for t in native),
        page_type=classify_page(' '.join(t['text'] for t in native),item.document_type),
        primary_token_count=len(native),text_extraction_method='region_routed_structural',
        ocr_status='REVIEW_REQUIRED' if payload['status']=='INCOMPLETE' else 'SUCCEEDED',
        selection_reasons=['STRUCTURAL_REGION_ROUTING_OPT_IN'],
        unresolved_image_boxes=[r['bbox_pdf'] for r in payload['regions'] if r['origin']=='RASTER_GAP' and r['processing_status'] not in ('PROCESSED','COVERED_BY_FALLBACK')])
    if payload['status']=='INCOMPLETE':
        row['warnings']+=['REGION_ROUTING_INCOMPLETE','TARGETED_OCR_INCOMPLETE_PAGE_COVERAGE']
    return native,primary,render_record
