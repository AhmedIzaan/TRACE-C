"""Role-aware stage plan; existing readers/rules remain authoritative."""
from dataclasses import asdict,replace
from pathlib import Path
import time

from src.demo.contracts import load_json,save_json,seal,unseal,checked,digest,DemoError,inside
from src.demo.samples import page_tokens,source_check
from src.ocr.artifacts import token_record,candidates_from_tokens,validate_page_tokens
from src.ocr.models import OCRToken
from src.ocr.checkpoints import Checkpoints
from src.ocr.disagreement import ComparisonConfig,compare_region_tokens
from src.ocr.selection import NativeTextSignals,OCRSelectionPolicy,decide_ocr
from src.ocr.ruled_tables import assign_ruled_cells
from src.ocr.rendering import RenderMetadata
from src.structural.resources import bounded_call
from src.structural.router import RoutingPolicy,RunBudget,BudgetExceeded
from src.evidence.extract_evidence import collect_evidence
from src.evidence.schema import validate_record
from src.evidence.grounding import verify_claim,passage
from .contracts import STAGES,Profile,code_binding,model_binding
from .readers import ReaderFactory,context,region,raster_bounds


def semantics(tokens,source,pdf,*,visual_proposals=(),visual_request=None):
    if source['role']!='structural':return None,None
    if not tokens and not visual_proposals:return [],[]
    from src.structural.run_context import _native_lines
    from src.structural.context_assembly import assemble_page
    from src.structural.semantic_observations import from_context
    from src.structural.discovery import discover
    from src.structural.relations import link
    from src.structural.semantic_schema import validate_bundle
    number=tokens[0]['page_number'] if tokens else visual_request['source']['page_number'];lines=_native_lines(pdf,tokens) if tokens else {}
    assembled=assemble_page(tokens,native_lines=lines.get(number,())) if tokens else []
    # Source page fields come from authoritative native/PDF metadata, not a model.
    import pymupdf as fitz
    with fitz.open(pdf) as doc:
        p=doc[number-1];s={**source,'page_number':number,'page_width_points':p.rect.width,'page_height_points':p.rect.height,
            'page_rotation_degrees':p.rotation,'coordinate_frame':'ROTATED_PAGE_POINTS'}
    observations=from_context(assembled,s)
    if visual_proposals:
        from src.structural.semantic_observations import from_visual
        if not visual_request or any(p['source']['document_sha256']!=source['document_sha256'] or p['source'].get('role')!=source['role'] for p in visual_proposals):raise DemoError('SEMANTIC_VISUAL_SOURCE_MISMATCH')
        observations += [from_visual(p,visual_request) for p in visual_proposals]
    candidates=discover(observations);relationships=link(candidates,observations)
    validate_bundle(candidates,relationships,observations)
    return candidates,relationships


def downstream(tokens,source,pdf,*,include_semantics=True,visual_proposals=(),visual_request=None):
    fields={**source,'page':tokens[0]['page_number'] if tokens else 1,'page_type':'GEOTECHNICAL' if source['role']=='geotechnical' else 'STRUCTURAL','sheet':None,'coordinate_frame':'ROTATED_PAGE_POINTS'}
    candidates=candidates_from_tokens(tokens,fields) if tokens else []
    tokenmap={t['token_id']:t for t in tokens};evidence=collect_evidence(candidates,tokenmap)
    for e in evidence:
        validate_record(e)
        if e['status']=='FOUND' and not verify_claim(e,passage([tokenmap[i] for i in e['source_token_ids']])[0],tokenmap):raise DemoError('EVIDENCE_VALIDATION_FAILED')
    sem,relationships=semantics(tokens,source,pdf,visual_proposals=visual_proposals,visual_request=visual_request) if include_semantics else (None,None)
    return {'candidates':candidates,'evidence_v1':evidence,'semantic_v2':sem,'semantic_relationships':relationships}


def execute_side(path,manifest,sample,role,workspace,output,profile,*,store,stage_runner=None,journal=None):
    from .admission import validate_side
    path=Path(path);workspace=Path(workspace);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    side=sample['sides'][role];source=side['source'];started=time.monotonic();stages=[];stage_started={}
    def report(stage,status,reason=None,**extra):
        entry={'role':role,'stage':stage,'status':status,'safe_reason_code':reason,'execution_kind':'FRESH',
            'started_at':stage_started.setdefault(stage,time.time()),'finished_at':None if status=='RUNNING' else time.time(),
            'runtime_seconds':None if status=='RUNNING' else time.time()-stage_started[stage],
            'source_token_ids':[],'input_identity':digest([source,side['page'],side['png_sha256'],asdict(profile)]),**extra}
        stages.append(entry)
        if journal:journal(stages)
        return entry
    report('SOURCE_VALIDATION','RUNNING');pdf,image,render=validate_side(path,manifest,sample,role,workspace)
    report('SOURCE_VALIDATION','SUCCEEDED',source_token_ids=side['context']['source_token_ids'])
    originals,meta=page_tokens(pdf,source,side['page_number']);box=side['context']['crop_bbox_pdf']
    fields={'project_id':manifest['project_id'],**source,'page':side['page_number'],'page_number':side['page_number'],
        'coordinate_frame':'ROTATED_PAGE_POINTS','page_type':'GEOTECHNICAL' if role=='geotechnical' else 'STRUCTURAL','sheet':None,'ocr_status':'BOUNDED_SAMPLE','native_text_reliable':True}
    native=[token_record(t,fields) for t in originals if inside(t.bbox_pdf,box)]
    report('NATIVE_EXTRACTION','SUCCEEDED' if native else 'NOT_APPLICABLE',source_token_ids=[t['token_id'] for t in native])
    decision=decide_ocr(NativeTextSignals.from_text(' '.join(t['text'] for t in native)),OCRSelectionPolicy())
    if not decision.native_text_reliable:
        for t in native:t.update(hypothesis_role='NATIVE_FALLBACK',review_action='REVIEW')
    needs=decision.should_ocr or side['context']['layout_extent']=='FULL_VECTOR_GRID_VISIBLE'
    diagnostic=profile.diagnostic_ocr and not needs
    report('OCR_ROUTING','SUCCEEDED','DIAGNOSTIC_TRACE_NOT_AUTHORITATIVE' if diagnostic else 'OCR_REQUIRED' if needs else 'RELIABLE_NATIVE_TEXT',
        routing={'primary_required':needs,'diagnostic_only':diagnostic,'native_reliable':decision.native_text_reliable,'scope':'REGISTERED_CROP_ONLY','full_document_ocr':False})
    policy={'source':source,'sample_id':sample['sample_id'],'crop':side['render'],'profile':asdict(profile),
        'code':code_binding(),'models':model_binding(workspace,profile)}
    checkpoints=Checkpoints(output/'checkpoints',policy,resume=output/'checkpoints')
    primary=secondary=();comparisons=();failed=[];cached=[];metrics={}
    for name in ('PADDLE_OCR','DOCTR_VERIFICATION'):
        if not needs and not diagnostic:report(name,'SKIPPED_BY_ROUTING','RELIABLE_NATIVE_TEXT');continue
        if name=='DOCTR_VERIFICATION' and not primary:
            report(name,'DEFERRED','PRIMARY_READER_NO_ELIGIBLE_TOKENS');failed.append(name);continue
        remaining=profile.total_seconds-(time.monotonic()-started)
        reserve=profile.verification_seconds+10 if name=='PADDLE_OCR' else 10
        seconds=min(profile.stage_seconds if name=='PADDLE_OCR' else profile.verification_seconds,remaining-reserve)
        if seconds<=0:report(name,'DEFERRED','VERIFICATION_OR_VALIDATION_BUDGET_RESERVED');failed.append(name);continue
        report(name,'RUNNING');budget=None;operation_started=time.monotonic()
        try:
            restored=checkpoints.load(name)
            if restored is None and (output/(name+'.json')).exists():
                recovered=store.read(checked(output,name+'.json'))
                if recovered.get('input_binding')!=digest(policy):raise DemoError('INFERENCE_RESULT_CHANGED')
                restored={'artifact':name+'.json','result_digest':digest(recovered)}
                checkpoints.save(name,restored,reusable=True)
            if restored is not None:
                payload=store.read(checked(output,restored['artifact']));cached.append(name)
                if digest(payload)!=restored['result_digest']:raise DemoError('INFERENCE_RESULT_CHANGED')
            else:
                models=policy['models']
                if stage_runner is None:
                    if name=='PADDLE_OCR' and any(not paths for key,paths in models.items() if key.startswith('paddle:')):raise DemoError('PADDLE_MODEL_ASSETS_MISSING')
                    if name=='DOCTR_VERIFICATION' and len(models['doctr'])<4:raise DemoError('DOCTR_MODEL_ASSETS_MISSING')
                    budget=RunBudget(RoutingPolicy(max_seconds=seconds,region_seconds=seconds,max_memory_mb=profile.memory_mb,max_crop_pixels=profile.max_pixels))
                    try:
                        payload,_=bounded_call(ReaderFactory(name,side,image,profile,workspace,primary,work=output/'tile_work'),'run',(),{},budget)
                    except Exception as first_error:
                        # At most one bounded continuation of an interrupted large
                        # crop; existing durable tiles/seams and admissions are reused.
                        extra=min(profile.stage_seconds,profile.total_seconds-(time.monotonic()-started)-profile.verification_seconds-10)
                        if name!='PADDLE_OCR' or render.pixel_width*render.pixel_height<=profile.tiled_threshold_pixels or not isinstance(first_error,BudgetExceeded) or str(first_error)!='REGION_TIMEOUT' or extra<=10:raise
                        report(name,'RUNNING','RESUMING_DURABLE_TILES_WITH_VERIFICATION_RESERVED',execution_kind='COMPATIBLE_TILE_CONTINUATION')
                        budget=RunBudget(RoutingPolicy(max_seconds=extra,region_seconds=extra,max_memory_mb=profile.memory_mb,max_crop_pixels=profile.max_pixels))
                        payload,_=bounded_call(ReaderFactory(name,side,image,profile,workspace,primary,work=output/'tile_work'),'run',(),{},budget)
                        payload['continued_after_timeout']=True
                    payload['sampled_peak_tree_rss_bytes']=budget.peak_worker_rss
                else:payload=stage_runner(name,side,image,primary)
                payload['input_binding']=digest(policy)
                store.write(output/(name+'.json'),payload)
                checkpoints.save(name,{'artifact':name+'.json','result_digest':digest(payload)},reusable=True)
            tokens=tuple(OCRToken.from_dict(t) for t in payload['tokens']);validate_page_tokens(tokens,context(side))
            reg=region(side)
            if any(t.region_id!=reg.region_id or not inside(t.bbox_pdf,raster_bounds(side)) for t in tokens):raise DemoError('OCR_SOURCE_CROP_MISMATCH')
            if name=='PADDLE_OCR':
                primary=tokens
                if reg.region_type.value=='TABLE_OR_SCHEDULE':
                    primary,cells,warnings=assign_ruled_cells(image,primary,render.transform,reg,max_pixels=profile.max_pixels)
                    metrics['table_topology']={'cells':[c.to_dict() for c in cells],'warnings':list(warnings),'associations_verified':False}
            else:secondary=tokens
            metrics[name]={k:v for k,v in payload.items() if k!='tokens'}
            incomplete=payload.get('status')!='SUCCEEDED'
            report(name,'PARTIAL' if tokens and incomplete else 'SUCCEEDED' if tokens else 'FAILED','NO_TEXT_RECOGNIZED' if not tokens else None,
                execution_kind='COMPATIBLE_INFERENCE_CACHE' if name in cached else 'FRESH_INFERENCE',source_token_ids=[t.token_id for t in tokens],
                runtime=payload.get('inference_seconds'),model=payload.get('provenance'),output_digest=digest(payload),output_artifact_hashes={name+'.json':digest(payload)},resources={k:v for k,v in payload.items() if k in ('pixels','peak_rss_kib','startup_seconds','inference_seconds','sampled_peak_tree_rss_bytes')})
            if not tokens or incomplete:failed.append(name)
        except Exception as error:
            from src.ocr.checkpoints import CheckpointError
            if isinstance(error,CheckpointError) or isinstance(error,DemoError) and str(error) in {'INFERENCE_ARTIFACT_AUTHENTICATION_FAILED','INFERENCE_RESULT_CHANGED','OCR_SOURCE_CROP_MISMATCH'}:raise
            reason=str(error) if isinstance(error,DemoError) else 'MEMORY_BUDGET_EXHAUSTED' if 'MEMORY_BUDGET' in str(error) else 'READER_TIMEOUT' if 'TIMEOUT' in str(error) else 'READER_STAGE_FAILED'
            metrics[name]={'status':'FAILED','safe_reason_code':reason,'failure_class':type(error).__name__,'elapsed_seconds':time.monotonic()-operation_started,'sampled_peak_tree_rss_bytes':budget.peak_worker_rss if budget is not None else None}
            report(name,'FAILED',reason,resources=metrics[name]);failed.append(name)
    if primary:comparisons=compare_region_tokens(region(side),primary,secondary,ComparisonConfig(),secondary_failed=not bool(secondary))
    decisions={ref:c for c in comparisons for ref in c['primary_token_ids']}
    primary_records=[token_record(t,fields,decision={'review_action':decisions.get(t.token_id,{}).get('review_action','ABSTAIN'),
        'agreement':decisions.get(t.token_id,{}).get('agreement'),'comparison_id':decisions.get(t.token_id,{}).get('comparison_id')}) for t in primary]
    secondary_records=[token_record(t,fields,hypothesis_role='SECONDARY',decision={'review_action':'REVIEW'}) for t in secondary]
    # Integer raster alignment can extend fractions of a PDF point beyond the
    # registered selection. Preserve raw polygons; edge observations and primary
    # readings supported by those edge tokens are excluded from evidence inputs.
    edges={t.token_id for t in primary+secondary if not inside(t.bbox_pdf,box)}
    excluded=set(edges)
    for c in comparisons:
        if edges.intersection(c['secondary_token_ids']):excluded.update(c['primary_token_ids'])
    for t in primary_records+secondary_records:
        t['source_scope_status']='REGISTERED_CROP_EDGE_REVIEW_REQUIRED' if t['token_id'] in excluded else 'WITHIN_REGISTERED_SELECTION'
        if t['token_id'] in excluded:t['value_hints_eligible']=False
    # A diagnostic reader never replaces reliable native source observations.
    authoritative=native+([] if diagnostic else [t for t in primary_records if t['token_id'] not in excluded])
    for t in authoritative:t['semantic_page_status']='PARTIAL' if failed else 'SUCCEEDED'
    report('EVIDENCE_EXTRACTION','RUNNING')
    derived=downstream(authoritative,source,pdf,include_semantics=False)
    report('EVIDENCE_EXTRACTION','SUCCEEDED',source_token_ids=[t['token_id'] for t in authoritative])
    if role=='structural':report('SEMANTIC_DISCOVERY','RUNNING')
    try:
        derived['semantic_v2'],derived['semantic_relationships']=semantics(authoritative,source,pdf)
    except Exception:
        failed.append('SEMANTIC_DISCOVERY');derived['semantic_v2']=[] if role=='structural' else None;derived['semantic_relationships']=[] if role=='structural' else None
    report('GEMINI_VISUAL','NOT_AUTHORIZED','NO_EXACT_CROP_CLOUD_AUTHORIZATION')
    report('SEMANTIC_DISCOVERY','FAILED' if 'SEMANTIC_DISCOVERY' in failed else 'SUCCEEDED' if role=='structural' else 'NOT_APPLICABLE','SEMANTIC_STAGE_FAILED' if 'SEMANTIC_DISCOVERY' in failed else None if role=='structural' else 'UNSUPPORTED_GEOTECHNICAL_V2')
    validate_side(path,manifest,sample,role,workspace)
    if policy['models']!=model_binding(workspace,profile):raise DemoError('MODEL_BINDING_CHANGED_DURING_RUN')
    report('RESULT_VALIDATION','SUCCEEDED')
    result={'role':role,'status':'PARTIAL' if failed or not authoritative else 'COMPLETED','stages':list({s['stage']:s for s in stages}.values()),'stage_history':stages,
        'source':source,'page':meta,'crop_bbox_pdf':box,'rendered_pixel_extent_pdf':raster_bounds(side),'boundary_excluded_token_ids':sorted(excluded),'crop_sha256':side['png_sha256'],
        'tokens':native+primary_records+secondary_records,'authoritative_token_ids':[t['token_id'] for t in authoritative],
        'native_token_ids':[t['token_id'] for t in native],'primary_observations':primary_records,'secondary_observations':secondary_records,
        'reader_comparisons':list(comparisons),'diagnostic_ocr_only':diagnostic,'metrics':metrics,**derived,
        'semantic_capability':'STRUCTURAL_V2' if role=='structural' else 'UNSUPPORTED_GEOTECHNICAL_V2',
        'visual_proposals':[],'engineering_verified':False,'comparison_ready':False,'cross_document_matching':False,
        'coverage':'BOUNDED_REGISTERED_CROP_ONLY','engineering_completeness_verified':False,'cloud_stage_complete':False,
        'omitted_partial_token_ids':side['context']['omitted_partial_token_ids'],'context_limitations':side['context']['limitations']+(['RASTER_EDGE_OBSERVATIONS_EXCLUDED_FROM_EVIDENCE'] if edges else []),
        'unresolved_reasons':failed+['ENGINEERING_APPLICABILITY_NOT_VERIFIED','GEMINI_NOT_AUTHORIZED'],
        'elapsed_seconds':time.monotonic()-started,'fresh_reader_calls':sum(m.get('reader_calls',0) for name,m in metrics.items() if name in ('PADDLE_OCR','DOCTR_VERIFICATION') and name not in cached),
        'cached_stages':cached,'cloud_requests':0}
    return result
