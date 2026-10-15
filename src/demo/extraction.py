"""Bounded original-block native extraction, through existing TRACE-C APIs."""
from pathlib import Path
from dataclasses import asdict
import pymupdf as fitz

from src.ocr.artifacts import token_record, candidates_from_tokens
from src.evidence.extract_evidence import collect_evidence
from src.evidence.schema import validate_record
from src.evidence.grounding import verify_claim, passage
from src.structural.run_context import _native_lines
from src.structural.context_assembly import assemble_page
from src.structural.semantic_observations import from_context
from src.structural.discovery import discover
from src.structural.relations import link
from src.structural.semantic_schema import validate_bundle
from .samples import source_check, page_tokens, validate_side
from .contracts import inside, bounds, DemoError


def extract_side(manifest, sample, role, *, directory, workspace, semantic=True, independent=True):
    side=sample['sides'][role]; source=manifest['sources'][role]
    validate_side(manifest,side,role,directory,workspace,independent=independent)
    pdf=source_check(workspace,source)
    originals,meta=page_tokens(pdf,source,side['page_number'])
    selected=[t for t in originals if inside(bounds(t.polygon_pdf),side['crop_bbox_pdf'])]
    omitted=[t.token_id for t in originals if t not in selected and
        fitz.Rect(t.bbox_pdf).intersects(fitz.Rect(side['crop_bbox_pdf']))]
    fields={'project_id':manifest['project_id'],**source,'page_number':side['page_number'],
        'page':side['page_number'],'coordinate_frame':'ROTATED_PAGE_POINTS','page_type':'OTHER_OR_MIXED',
        'sheet':None,'ocr_status':'BOUNDED_NATIVE_ONLY','native_text_reliable':False}
    tokens=[token_record(t,fields) for t in selected]
    for t in tokens:t['semantic_page_status']='BOUNDED_NATIVE_ONLY'
    if len(tokens)>500 or sum(len(t['text']) for t in tokens)>100_000:raise DemoError('NATIVE_TOKEN_BUDGET')
    candidates=candidates_from_tokens(tokens,fields)
    tokenmap={t['token_id']:t for t in tokens}
    records=collect_evidence(candidates,tokenmap)
    for r in records:
        validate_record(r)
        if r['status']=='FOUND' and not verify_claim(r,passage([tokenmap[i] for i in r['source_token_ids']])[0],tokenmap):
            raise DemoError('INVALID_EVIDENCE_RECORD')
    sem=[];relationships=[]
    if semantic and role=='structural' and tokens:
        lines=_native_lines(pdf,tokens)
        context=assemble_page(tokens,native_lines=lines[side['page_number']])
        obs=from_context(context,{**source,**meta})
        sem=discover(obs);relationships=link(sem,obs);validate_bundle(sem,relationships,obs)
    source_check(workspace,source)
    return {'role':role,'status':'COMPLETED' if tokens else 'PARTIAL','execution_kind':'FRESH_NATIVE_EXTRACTION',
        'preparation_reuse':'SOURCE_BOUND_SELECTION_AND_CROP_ONLY','coverage':'BOUNDED_NATIVE_BLOCKS_ONLY',
        'processing_stage':'NATIVE_EXTRACTION_AND_EXISTING_RULE_VERIFICATION',
        'tokens':tokens,'candidates':candidates,'evidence_v1':records,
        'semantic_v2':sem if role=='structural' else None,'semantic_relationships':relationships if role=='structural' else None,
        'semantic_capability':'STRUCTURAL_V2' if role=='structural' else 'UNSUPPORTED_GEOTECHNICAL_V2',
        'omitted_partial_token_ids':omitted,'unresolved_reasons':['NO_RASTER_OCR_ATTEMPTED','ENGINEERING_APPLICABILITY_NOT_VERIFIED']+
            (['PARTIAL_NATIVE_BLOCKS_OMITTED'] if omitted else [])+(['NO_NATIVE_TEXT_REQUIRES_OCR'] if not tokens else []),
        'cloud_requests':0,'ocr_calls':0,'engineering_verified':False,'cross_document_matching':False}
