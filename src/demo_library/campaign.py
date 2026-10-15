"""Versioned curation extension. Existing demo v1/API and engineering engines stay intact."""
from dataclasses import asdict
import html
import json
from pathlib import Path
import time
import tempfile

import pymupdf as fitz

from src.demo.contracts import (DemoError,checked,load_json,save_json,seal,unseal,digest,
    identifier,bounds,inside,box_ok)
from src.demo.samples import CATALOG,source_check,page_tokens
from src.ocr.rendering import RenderConfig,render_pdf_region,sha256_file,region_pixel_geometry
from .ranking import CurationConfig,rank_text,choose,RANKING_VERSION
from .context import expand,vector_tables,padded

ARTIFACT='TRACE_C_CURATED_DEMO_EXTENSION_V1'
DEFAULT_VISUAL='outputs/evaluations/phase3b_oaks_sample_20261013_01/registered/sample.json'


def binding():
    root=Path(__file__).resolve().parents[2]
    from src.demo.contracts import code_binding
    return {'curation':{str(p.relative_to(root)):sha256_file(p) for p in sorted(Path(__file__).parent.glob('*.py'))},
        'upstream':code_binding(),'pymupdf_version':fitz.VersionBind,'ranking_version':RANKING_VERSION}


def load_inputs(workspace,dataset,catalog):
    entry=catalog[dataset];run=checked(workspace,entry['run']+'/pipeline_summary.json').parent
    inputs=[run/'pipeline_summary.json',run/'separated_documents/document_pair_manifest.json',
        run/'evidence_candidates.jsonl',run/'comparisons/comparison_inventory.jsonl']
    for p in inputs:checked(workspace,str(p.relative_to(workspace)))
    pair=load_json(inputs[1]);summary=load_json(inputs[0]);sources={}
    for role in ('geotechnical','structural'):
        if role not in pair:continue
        s={k:pair[role][k] for k in ('role','document_id','document_sha256','document_name','source_path','document_type')}
        if s['role']!=role or s['document_sha256']!=entry['hashes'].get(role):raise DemoError('UNAPPROVED_SOURCE')
        p=source_check(workspace,s)
        if summary['pair'].get(role+'_document_id')!=s['document_id']:raise DemoError('PAIR_IDENTITY_MISMATCH')
        with fitz.open(p) as doc:s['page_count']=len(doc)
        sources[role]=s
    candidates=[]
    if inputs[2].stat().st_size>50_000_000:raise DemoError('INVENTORY_TOO_LARGE')
    ids=set()
    for line in inputs[2].read_text().splitlines():
        if not line.strip():continue
        c=json.loads(line)
        if c['candidate_id'] in ids:raise DemoError('DUPLICATE_CANDIDATE_ID')
        ids.add(c['candidate_id']);candidates.append(c)
        if len(candidates)>10000:raise DemoError('CANDIDATE_BUDGET')
    return {'project_id':pair['project_id'],'sources':sources,'candidates':candidates,
        'input_bindings':{str(p.relative_to(workspace)):sha256_file(p) for p in inputs}}


def _token_dict(t):
    return {'token_id':t.token_id,'text':t.text,'polygon_pdf':[list(p) for p in t.polygon_pdf],
        'engine':t.engine,'engine_version':t.engine_version,'confidence':t.confidence,'review_action':'NATIVE_NOT_SCORED'}


def native_pool(workspace,dataset,inputs,config):
    groups={};diagnostics=[]
    roles={s['document_id']:role for role,s in inputs['sources'].items()}
    for c in inputs['candidates']:
        role=roles.get(c['document_id'])
        if role is None:raise DemoError('CANDIDATE_SOURCE_UNKNOWN')
        cid=c['candidate_id']
        if not str(c.get('extraction_method','')).startswith('native_pdf_text') or not c.get('bbox'):
            diagnostics.append({'candidate_ids':[cid],'decision':'REJECTED','reasons':['AUTHORITATIVE_NATIVE_GEOMETRY_UNAVAILABLE']});continue
        key=digest([role,c['page_number'],c['bbox']])
        groups.setdefault(key,[]).append(c)
    initial=[]
    for key,cs in sorted(groups.items()):
        cs=sorted(cs,key=lambda c:c['candidate_id']);c=cs[0]
        ranking=rank_text(c['source_text'],[c['evidence_type'] for c in cs])
        row={'key':key,'dataset_id':dataset,'role':roles[c['document_id']],
            'candidate_ids':[c['candidate_id'] for c in cs],'concepts':sorted({c['evidence_type'] for c in cs}),
            'page_number':c['page_number'],'ranking':ranking,'source_excerpt':c['source_text'][:180]}
        if ranking['rejection_reasons']:
            diagnostics.append({**row,'decision':'REJECTED','reasons':ranking['rejection_reasons']});continue
        initial.append((row,cs))
    result=[];page_cache={};counts={};started=time.monotonic()
    for row,cs in sorted(initial,key=lambda x:(-x[0]['ranking']['score'],x[0]['key'])):
        role=row['role'];counts[role]=counts.get(role,0)+1
        if counts[role]>config.candidates_per_role:
            diagnostics.append({**row,'decision':'DEFERRED','reasons':['ROLE_LOCALIZATION_BUDGET']});continue
        if time.monotonic()-started>config.max_seconds:raise DemoError('CURATION_TIME_BUDGET')
        source=inputs['sources'][role];pdf=Path(workspace)/source['source_path'];number=row['page_number']
        try:
            cachekey=(role,number)
            if cachekey not in page_cache:
                tokens,meta=page_tokens(pdf,source,number)
                if len(tokens)>config.max_native_tokens:raise DemoError('NATIVE_PAGE_TOKEN_BUDGET')
                with fitz.open(pdf) as doc:
                    p=doc[number-1];matrix=p.rotation_matrix
                    tables,limit=vector_tables(p,config)
                page_cache[cachekey]=(tokens,meta,matrix,tables,limit)
            tokens,meta,matrix,tables,limit=page_cache[cachekey]
            c=cs[0]
            box=c['bbox'] if c.get('coordinate_frame')=='ROTATED_PAGE_POINTS' else list(fitz.Rect(c['bbox'])*matrix)
            if c.get('coordinate_frame') not in (None,'ROTATED_PAGE_POINTS'):raise DemoError('UNKNOWN_COORDINATE_FRAME')
            matches=[t for t in tokens if c['source_text'] in t.text and not t.reading_warnings and
                all(abs(a-b)<.15 for a,b in zip(bounds(t.polygon_pdf),box))]
            if len(matches)!=1:raise DemoError('NATIVE_SOURCE_NOT_UNIQUE')
            t=matches[0]
            if len(t.text)>16384:raise DemoError('SOURCE_TEXT_BUDGET')
            ranking=rank_text(t.text,row['concepts'])
            context=expand(t,tokens,meta,config,tables,limit)
            if not ranking['rule_proposals'] and context['layout_extent']!='FULL_VECTOR_GRID_VISIBLE':
                raise DemoError('LABEL_VALUE_ASSOCIATION_UNSUPPORTED_OUTSIDE_TABLE')
            if context['layout_extent']=='FULL_VECTOR_GRID_VISIBLE':
                ranking['components']['visible_grid_context']=16;ranking['score']=min(100,ranking['score']+16)
                ranking['reasons'].append('VECTOR_GRID_VISIBLE_NO_CELL_ASSOCIATIONS_CREATED')
            if ranking['score']<config.minimum_score:raise DemoError('BELOW_RELEVANCE_THRESHOLD')
            included=[_token_dict(x) for x in tokens if x.token_id in context['context_token_ids']]
            item={**row,'ranking':ranking,'source':source,'page':meta,'observation':_token_dict(t),
                'context_observations':included,'context':context,'observation_kind':'NATIVE_PDF_TEXT'}
            result.append(item)
            diagnostics.append({**row,'ranking':ranking,'decision':'ELIGIBLE','reasons':ranking['reasons']})
        except DemoError as e:
            diagnostics.append({**row,'decision':'REJECTED','reasons':[str(e)]})
    for s in inputs['sources'].values():source_check(workspace,s)
    return result,diagnostics


def visual_candidate(workspace,path,datasets,config):
    from src.structural.visual.samples import load_sample
    body,selection,request=load_sample(path,workspace=workspace)
    source=selection.source
    matches=[(d,role,s) for d,ds in datasets.items() for role,s in ds['sources'].items()
        if s['document_sha256']==source['document_sha256']]
    if len(matches)!=1:raise DemoError('VISUAL_SOURCE_NOT_APPROVED')
    dataset,role,s=matches[0];pdf=source_check(workspace,s)
    tokens,meta=page_tokens(pdf,s,source['page_number'])
    crop=padded(selection.bbox_pdf,meta,config.padding_points)
    _,_,w,h=region_pixel_geometry(crop,config.dpi)
    if w*h>config.max_pixels:raise DemoError('VISUAL_PIXEL_BUDGET')
    included=[_token_dict(t) for t in tokens if inside(bounds(t.polygon_pdf),crop)]
    ref={'registered_sample_path':str(Path(path).resolve().relative_to(Path(workspace).resolve())),
        'registered_sample_sha256':body['sample_sha256'],'selection_id':selection.manifest()['selection_id'],
        'original_crop_sha256':request.manifest['crop_sha256'],'original_bbox_pdf':list(selection.bbox_pdf)}
    return {'key':digest(ref),'dataset_id':dataset,'role':role,'candidate_ids':[], 'concepts':[],
        'source':s,'page':meta,'page_number':source['page_number'],
        'observation_kind':'SOURCE_BOUND_VISUAL_REGION','observation':ref,'context_observations':included,
        'context':{'crop_bbox_pdf':crop,'anchor_bbox_pdf':list(selection.bbox_pdf),'source_token_ids':[],
            'context_token_ids':sorted(t['token_id'] for t in included),'omitted_partial_token_ids':[],
            'layout_extent':'BOUNDED_VISUAL_REGION','vector_grid_bbox_pdf':None,
            'limitations':['VISUAL_TEXT_NOT_TRANSCRIBED_THIS_MILESTONE','OUTSIDE_REGION_UNKNOWN'],
            'association_status':'UNRESOLVED','engineering_conditions_complete':False,'context_relationships_created':0},
        'ranking':{'version':RANKING_VERSION,'score':80,'components':{'existing_source_bound_visual_investigation':80},
            'reasons':['EXISTING_LOCAL_SOURCE_GEOMETRY_INDEPENDENTLY_REVALIDATED'], 'rejection_reasons':[],
            'rule_proposals':[],'unit_observations':[],'qualifiers':[],'conditions':[],'scope_cues':[],
            'evidence_status':'PREPARATION_ONLY_NOT_EXTRACTED'}}


def capabilities(item):
    visual=item['observation_kind']=='SOURCE_BOUND_VISUAL_REGION'
    table=item['context']['layout_extent'] in {'FULL_VECTOR_GRID_VISIBLE','TABLE_CONTEXT_INCOMPLETE'}
    return {'native_text_available':bool(item['context_observations']),
        'native_text_observation_count':len(item['context_observations']),
        'ocr_likely_needed':visual,'independent_ocr_verification':'REQUIRED_IF_OCR_USED',
        'gemini_visual_useful':visual or table,'gemini_reason':'VISUAL_OR_TABLE_LAYOUT_INVESTIGATION' if visual or table else 'OPTIONAL_IF_READING_UNRESOLVED',
        'cloud_authorization':'NOT_AUTHORIZED','fresh_inference_performed':False,
        'note_table_context':item['context']['layout_extent'],'context_limitations':item['context']['limitations'],
        'structural_semantic_v2_applicable':item['role']=='structural',
        'geotechnical_equivalent_semantic_v2':False,'engineering_applicability':'UNRESOLVED',
        'prepared':True,'extracted_this_milestone':False,'independently_reader_verified':False,
        'human_review':'OWNER_REVIEW_PENDING','supervisor_suitability':'CANDIDATE_FOR_SOURCE_REVIEW',
        'models_successfully_run_claimed':False}


def plan(workspace,config,catalog=None,visual_path=None):
    catalog=catalog or CATALOG;datasets={d:load_inputs(workspace,d,catalog) for d in sorted(catalog)}
    pool=[];diagnostics=[]
    for d,inputs in datasets.items():
        eligible,rows=native_pool(workspace,d,inputs,config);pool+=eligible
        diagnostics += [{'dataset_id':d,**r} for r in rows]
    visual=None
    if visual_path is not None:visual=visual_candidate(workspace,visual_path,datasets,config)
    selected=choose(pool,config,visual)
    selected_keys={x['key'] for x in selected}
    for row in diagnostics:
        if row['decision']=='ELIGIBLE':row['decision']='SELECTED' if row['key'] in selected_keys else 'NOT_SELECTED_LIBRARY_BUDGET_OR_DIVERSITY'
    return datasets,selected,diagnostics


def prepare(workspace,output,*,config=None,catalog=None,visual_path=None):
    workspace=Path(workspace).resolve();output=Path(output).absolute();config=config or CurationConfig()
    if output.exists() or 'test_data' in {p.casefold() for p in output.parts} or any(p.is_symlink() for p in (output,*output.parents)):
        raise DemoError('FRESH_SAFE_CAMPAIGN_REQUIRED')
    datasets,selected,diagnostics=plan(workspace,config,catalog,visual_path)
    if not selected:raise DemoError('NO_ELIGIBLE_CURATION_SAMPLES')
    for ds in datasets.values():
        for s in ds['sources'].values():
            if output in (workspace/s['source_path']).parents:raise DemoError('OUTPUT_CONTAINS_SOURCE')
    output.mkdir(parents=True,mode=0o700)
    manifests=[]
    for d,inputs in datasets.items():
        directory=output/d;directory.mkdir(mode=0o700)
        samples=[]
        for item in [s for s in selected if s['dataset_id']==d]:
            folder=identifier('curated-',{'item':item,'config':asdict(config)})
            rendered=render_pdf_region(source_check(workspace,item['source']),item['page_number'],directory/'samples'/folder,
                clip_bbox_pdf=item['context']['crop_bbox_pdf'],config=RenderConfig(dpi=config.dpi,max_pixel_count=config.max_pixels),source_label=d+'/'+item['role'])
            if rendered.image_path.stat().st_size>config.max_image_bytes:raise DemoError('IMAGE_BYTE_BUDGET')
            body={'dataset_id':d,'project_id':inputs['project_id'],'topic':'+'.join(item['concepts']) or 'visual_reading_investigation',
                'pairing_status':'SINGLE_SIDED','sides':{item['role']:{**item,'png_path':str(rendered.image_path.relative_to(directory)),
                    'png_sha256':sha256_file(rendered.image_path),'pixel_width':rendered.metadata.pixel_width,
                    'pixel_height':rendered.metadata.pixel_height,'render':rendered.metadata.to_dict(),
                    'capability_assessment':capabilities(item)}},
                'association_status':'UNRESOLVED','engineering_verified':False,'comparison_ready':False}
            samples.append({'sample_id':identifier('curated-sample-',body),**body})
        bindings=dict(inputs['input_bindings'])
        if visual_path:bindings[str(Path(visual_path).resolve().relative_to(workspace))]=sha256_file(Path(visual_path))
        manifest=seal({'schema_version':1,'artifact_type':ARTIFACT,'extension_version':1,
            'extends':'TRACE_C_DEMO_SAMPLES_V1','legacy_reader_compatible':False,
            'dataset_id':d,'project_id':inputs['project_id'],'sources':inputs['sources'],
            'config':asdict(config),'preparation_binding':binding(),'input_bindings':bindings,
            'catalog':{d:(catalog or CATALOG)[d]},'samples':samples,
            'visual_source_path':str(Path(visual_path).resolve().relative_to(workspace)) if visual_path else None,
            'cloud_requests':0,'ocr_calls':0,'engineering_verified':False})
        save_json(directory/'manifest.json',manifest);manifests.append(manifest)
    save_json(output/'selection_diagnostics.json',seal({'schema_version':1,'config':asdict(config),'ranking_version':RANKING_VERSION,
        'decisions':diagnostics,'selected_count':len(selected),'matching_performed':False}))
    save_json(output/'campaign.json',seal({'schema_version':1,'manifests':{m['dataset_id']:sha256_file(output/m['dataset_id']/'manifest.json') for m in manifests},
        'config':asdict(config),'selected_count':len(selected),'source_cloud_authorization':'NOT_AUTHORIZED',
        'diagnostics_sha256':sha256_file(output/'selection_diagnostics.json')}))
    for m in manifests:write_gallery(output/m['dataset_id'],m)
    write_index(output,manifests,diagnostics)
    validate(output,workspace=workspace,independent=True)
    return manifests


def validate(output,*,workspace,independent=True):
    output=Path(output);workspace=Path(workspace).resolve();campaign=unseal(load_json(checked(output,'campaign.json')))
    config=CurationConfig(**campaign['config'])
    if campaign['source_cloud_authorization']!='NOT_AUTHORIZED':raise DemoError('CURATED_TRUST_PROMOTION')
    diagnostic_path=checked(output,'selection_diagnostics.json')
    if sha256_file(diagnostic_path)!=campaign['diagnostics_sha256']:raise DemoError('CURATED_DIAGNOSTICS_CHANGED')
    unseal(load_json(diagnostic_path))
    manifests={d:load_json(checked(output,d+'/manifest.json')) for d in campaign['manifests']}
    catalog={d:m['catalog'][d] for d,m in manifests.items()}
    visual_paths={m['visual_source_path'] for m in manifests.values()}
    if len(visual_paths)!=1:raise DemoError('CURATED_CONFIGURATION_CHANGED')
    visual_rel=next(iter(visual_paths))
    inputs_by_dataset,selected,diagnostics=plan(workspace,config,catalog,
        checked(workspace,visual_rel) if visual_rel else None)
    if (campaign['selected_count']!=len(selected) or
        load_json(diagnostic_path)['decisions']!=diagnostics):raise DemoError('CURATED_SELECTION_CHANGED')
    count=0
    for dataset,h in campaign['manifests'].items():
        path=checked(output,dataset+'/manifest.json')
        if sha256_file(path)!=h:raise DemoError('CURATED_MANIFEST_HASH_CHANGED')
        m=load_json(path);unseal(m)
        if (m['artifact_type']!=ARTIFACT or m['schema_version']!=1 or m['extension_version']!=1 or
            m['dataset_id']!=dataset or m['engineering_verified'] is not False or m['cloud_requests']!=0):raise DemoError('CURATED_SCHEMA_INVALID')
        if m['preparation_binding']!=binding():raise DemoError('CURATION_CODE_CHANGED')
        for rel,expected in m['input_bindings'].items():
            if sha256_file(checked(workspace,rel))!=expected:raise DemoError('CURATION_INPUT_CHANGED')
        if m['config']!=campaign['config']:raise DemoError('CURATED_CONFIGURATION_CHANGED')
        inputs=inputs_by_dataset[dataset]
        if inputs['sources']!=m['sources']:raise DemoError('CURATED_SOURCE_CHANGED')
        items={item['key']:item for item in selected if item['dataset_id']==dataset}
        observed_keys=[side['key'] for x in m['samples'] for side in x['sides'].values()]
        if len(observed_keys)!=len(set(observed_keys)) or set(observed_keys)!=set(items):raise DemoError('CURATED_SELECTION_CHANGED')
        for sample in m['samples']:
            if sample['sample_id']!=identifier('curated-sample-',{k:v for k,v in sample.items() if k!='sample_id'}):raise DemoError('CURATED_SAMPLE_CHANGED')
            if sample['pairing_status']!='SINGLE_SIDED' or sample['association_status']!='UNRESOLVED' or sample['engineering_verified'] is not False or sample['comparison_ready'] is not False or len(sample['sides'])!=1:raise DemoError('CURATED_TRUST_PROMOTION')
            for role,side in sample['sides'].items():
                expected=items.get(side['key'])
                if expected is None or side['role']!=role or any(digest(side.get(k))!=digest(v) for k,v in expected.items()):raise DemoError('CURATED_OBSERVATION_CHANGED')
                if side['capability_assessment']!=capabilities(expected):raise DemoError('CAPABILITY_PROMOTION')
                source=source_check(workspace,side['source']);meta=side['page'];box=side['context']['crop_bbox_pdf']
                box_ok(box,meta['page_width_points'],meta['page_height_points'])
                if not inside(side['context']['anchor_bbox_pdf'],box):raise DemoError('CURATED_ANCHOR_CLIPPED')
                image=checked(path.parent,side['png_path'])
                if image.stat().st_size>config.max_image_bytes:raise DemoError('IMAGE_BYTE_BUDGET')
                _,_,w,h=region_pixel_geometry(box,config.dpi)
                if w*h>config.max_pixels or (w,h)!=(side['pixel_width'],side['pixel_height']):raise DemoError('CURATED_PIXEL_GEOMETRY')
                pix=fitz.Pixmap(str(image))
                if (sha256_file(image)!=side['png_sha256'] or side['png_sha256']!=side['render']['image_sha256'] or
                    (pix.width,pix.height)!=(side['pixel_width'],side['pixel_height'])):raise DemoError('CURATED_IMAGE_CHANGED')
                if independent:
                    with tempfile.TemporaryDirectory() as temp:
                        r=render_pdf_region(source,side['page_number'],temp,clip_bbox_pdf=box,
                            config=RenderConfig(dpi=config.dpi,max_pixel_count=config.max_pixels),source_label=dataset+'/'+role,refresh=True)
                        if digest(r.metadata.to_dict())!=digest(side['render']) or r.metadata.is_blank:raise DemoError('CURATED_INDEPENDENT_RENDER_MISMATCH')
                count+=1
    return {'validated_crops':count,'source_geometry_image_integrity':'PASS','semantic_matching':'NOT_PERFORMED',
        'visual_interpretation':'HUMAN_REVIEW_REQUIRED','cloud_requests':0,'ocr_calls':0}


def write_gallery(directory,manifest):
    parts=['<!doctype html><meta charset="utf-8"><title>TRACE-C curated source review</title>',
        '<style>body{font:16px system-ui;max-width:1400px;margin:auto}article{border:1px solid #ccc;margin:16px;padding:16px}img{max-width:100%;max-height:650px}</style>',
        '<h1>'+html.escape(manifest['dataset_id'])+' — curated review</h1>',
        '<p>Preparation only. Source/geometry and rerender checks are separate from text accuracy, applicability, independent reader verification and cloud authorization. Owner review pending.</p>']
    for sample in manifest['samples']:
        parts.append('<article><h2>'+html.escape(sample['topic'])+'</h2>')
        for role,side in sample['sides'].items():
            parts.append('<h3>'+role+' / page '+str(side['page_number'])+'</h3><img src="'+html.escape(side['png_path'],quote=True)+'">')
            parts.append('<pre>'+html.escape(json.dumps({'sample_id':sample['sample_id'],'source':side['source'],
                'context':side['context'],'ranking':side['ranking'],'capabilities':side['capability_assessment']},indent=2))+'</pre>')
        parts.append('</article>')
    from src.ocr.checkpoints import _durable_write
    _durable_write(Path(directory)/'review.html','\n'.join(parts))


def write_index(output,manifests,diagnostics):
    from src.ocr.checkpoints import _durable_write
    links=['<!doctype html><meta charset="utf-8"><title>Curated TRACE-C library</title>',
        '<h1>Curated local source review</h1><p>Single-sided source examples; no verified cross-document matches. Cloud transmission not authorized.</p>']
    for m in manifests:
        links.append('<p><a href="'+m['dataset_id']+'/review.html">'+html.escape(m['dataset_id'])+' — '+str(len(m['samples']))+' source samples</a></p>')
    links.append('<a href="selection_diagnostics.html">Rejected, deferred and alternative selections</a>')
    _durable_write(Path(output)/'review.html','\n'.join(links))
    rows=['<!doctype html><meta charset="utf-8"><title>Selection diagnostics</title><h1>Selection decisions</h1>',
        '<p>Local source excerpts, ranking signals and unresolved alternatives. No engineering matching performed.</p>']
    for d in diagnostics:
        rows.append('<details><summary>'+html.escape(d['dataset_id']+' / '+d['decision']+' / '+str(d.get('page_number','?')) )+'</summary><pre>'+html.escape(json.dumps(d,indent=2))+'</pre></details>')
    _durable_write(Path(output)/'selection_diagnostics.html','\n'.join(rows))
