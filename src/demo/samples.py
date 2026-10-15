"""Automatic bounded sample selection from completed local comparison inventories."""
from dataclasses import asdict
import html
import json
from pathlib import Path
import tempfile

import pymupdf as fitz

from src.ocr.artifacts import native_tokens
from src.ocr.models import OCRPageContext
from src.ocr.rendering import RenderConfig, render_pdf_region, sha256_file, region_pixel_geometry
from src.extraction.baseline_candidate_extractor import normalize_text
from .contracts import (PreparationConfig, DemoError, VERSION, ROLES, checked, load_json, save_json,
    seal, validate_manifest_shape, identifier, digest, box_ok, inside, bounds, code_binding)

# These exact pairs are documented exposed local development sources. This is not cloud consent.
CATALOG = {
 'oaks': {'run':'outputs/oaks_pair', 'hashes':{
  'geotechnical':'710d6a192f78903570e4aa638d2cf3e72406d5a056d35ec7465be22b4e166c7a',
  'structural':'b706fa2a63126ad461fb95d82e80399cdd8a334f01e5e4a15008d43290eac8af'}},
 'san_gabriel': {'run':'outputs/san_gabriel_pair', 'hashes':{
  'geotechnical':'9c2debf449f4593a79418c697f826845e4e21ce3603c7fe749fbe3930b90ae1a',
  'structural':'2866a5f8a000229e77518ffe667085f75f60353f75f837ca6c5403b17f3b25e0'}}}
TOPICS = ('foundation_bearing_pressure','minimum_footing_embedment','compaction_requirement',
          'minimum_footing_width','seismic_parameters','groundwater_coordination',
          'foundation_system_coordination','slab_subgrade_coordination')


def source_check(workspace, source):
    path = checked(workspace, source['source_path'])
    if path.suffix.lower() != '.pdf' or path.stat().st_size > 200_000_000:
        raise DemoError('INVALID_SOURCE_PDF')
    if sha256_file(path) != source['document_sha256'] or source['document_id'] != source['document_sha256'][:16]:
        raise DemoError('SOURCE_HASH_MISMATCH')
    return path


def page_tokens(pdf, source, number):
    with fitz.open(pdf) as doc:
        if type(number) is not int or not 1 <= number <= len(doc): raise DemoError('INVALID_SOURCE_PAGE')
        page = doc[number-1]
        context = OCRPageContext(source['document_id'], source['document_name'], number,
            page.rect.width,page.rect.height,source['document_type'])
        tokens = native_tokens(page,context)
        meta={'page_number':number, 'page_width_points':page.rect.width,'page_height_points':page.rect.height,
              'page_rotation_degrees':page.rotation,'coordinate_frame':'ROTATED_PAGE_POINTS'}
    return tokens,meta


def anchor(workspace, source, candidate, config):
    pdf=source_check(workspace,source)
    if candidate.get('document_id') != source['document_id'] or not str(candidate.get('extraction_method','')).startswith('native_pdf_text'):
        raise DemoError('NO_AUTHORITATIVE_NATIVE_GEOMETRY')
    tokens,meta=page_tokens(pdf,source,candidate['page_number'])
    text=normalize_text(candidate['source_text'])
    legacy=candidate.get('bbox')
    if not legacy: raise DemoError('GEOMETRY_UNAVAILABLE')
    with fitz.open(pdf) as doc:
        p=doc[candidate['page_number']-1]
        if candidate.get('coordinate_frame') == 'ROTATED_PAGE_POINTS': bb=list(legacy)
        elif candidate.get('coordinate_frame') is None: bb=list(fitz.Rect(legacy)*p.rotation_matrix)
        else: raise DemoError('UNSUPPORTED_COORDINATE_FRAME')
    # Legacy geometry becomes trustworthy only after matching the original native block.
    matches=[t for t in tokens if text and text in t.text and
             all(abs(a-b)<0.15 for a,b in zip(bounds(t.polygon_pdf),bb)) and not t.reading_warnings]
    if len(matches)!=1: raise DemoError('SOURCE_OBSERVATION_NOT_UNIQUE')
    t=matches[0]; x0,y0,x1,y1=bounds(t.polygon_pdf); pad=config.padding_points
    crop=[max(0,x0-pad),max(0,y0-pad),min(meta['page_width_points'],x1+pad),min(meta['page_height_points'],y1+pad)]
    box_ok(crop,meta['page_width_points'],meta['page_height_points'])
    _,_,w,h=region_pixel_geometry(crop,config.dpi)
    if w*h>config.max_pixels: raise DemoError('CROP_PIXEL_BUDGET')
    return {'source_role':source['role'],**meta,'crop_bbox_pdf':crop,
        'anchor_bbox_pdf':bounds(t.polygon_pdf),'source_candidate_ids':[candidate['candidate_id']],
        'source_token_ids':[t.token_id],'source_text':text,'anchor_text':t.text,
        'polygon_pdf':[list(p) for p in t.polygon_pdf], 'extraction_method':candidate['extraction_method'],
        'selection_rationale':'Existing topic candidate independently matched to original native PDF block',
        'validation':{'source_identity':'PASS','crop_geometry':'PASS','image_integrity':'PENDING',
            'native_text_visibility':'PASS_SOURCE_BLOCK_FULLY_INCLUDED',
            'visual_legibility':'HUMAN_REVIEW_REQUIRED','semantic_pairing':'SCOPE_UNRESOLVED'}}


def prepare_dataset(workspace, output_root, dataset, *, config=None, catalog=None):
    workspace=Path(workspace).resolve(); config=config or PreparationConfig(); catalog=catalog or CATALOG
    if dataset not in catalog: raise DemoError('UNKNOWN_DATASET')
    entry=catalog[dataset]; run=checked(workspace,entry['run']+'/pipeline_summary.json').parent
    inputs=[run/'pipeline_summary.json',run/'separated_documents/document_pair_manifest.json',
            run/'evidence_candidates.jsonl',run/'comparisons/comparison_inventory.jsonl']
    for p in inputs: checked(workspace,str(p.relative_to(workspace)))
    pair=load_json(inputs[1]); sources={}
    for role in ROLES:
        if role not in pair: continue
        s={k:pair[role][k] for k in ('role','document_id','document_sha256','document_name','source_path','document_type')}
        if s['role']!=role or s['document_sha256']!=entry['hashes'].get(role): raise DemoError('UNAPPROVED_SOURCE')
        pdf=source_check(workspace,s)
        with fitz.open(pdf) as doc: s['page_count']=len(doc)
        sources[role]=s
    summary=load_json(inputs[0])
    for role,s in sources.items():
        if summary['pair'].get(role+'_document_id')!=s['document_id']: raise DemoError('PAIR_IDENTITY_MISMATCH')
    if inputs[2].stat().st_size>50_000_000 or inputs[3].stat().st_size>50_000_000: raise DemoError('INVENTORY_TOO_LARGE')
    candidates={c['candidate_id']:c for c in (json.loads(l) for l in inputs[2].read_text().splitlines() if l)}
    inventory=[json.loads(l) for l in inputs[3].read_text().splitlines() if l]
    selected=[]; omissions=[]; used=set()
    inventory.sort(key=lambda r:(TOPICS.index(r['comparison_type']) if r['comparison_type'] in TOPICS else 100,r['comparison_type']))
    for row in inventory:
        if len(selected)>=config.max_samples: break
        sides={}; alternatives={}
        for role,key in [('geotechnical','geotechnical_candidates'),('structural','drawing_candidates')]:
            if role not in sources: continue
            options=row.get(key,[])[:config.max_alternatives]; alternatives[role]=[o['candidate_id'] for o in options]
            # Value-bearing passages first, stable tie-break; grouping is never a verified match.
            options=sorted(options,key=lambda o:(not bool(o.get('compatible_values')),o['page_number'],o['candidate_id']))
            for option in options:
                cid=option['candidate_id']
                if cid not in candidates: raise DemoError('INVENTORY_CANDIDATE_MISSING')
                try: side=anchor(workspace,sources[role],candidates[cid],config)
                except DemoError as e:
                    omissions.append({'topic':row['comparison_type'],'role':role,'candidate_id':cid,'reason':str(e)})
                    continue
                if (role,side['page_number'],tuple(side['anchor_bbox_pdf'])) in used: continue
                sides[role]=side; break
        if not sides:
            omissions.append({'topic':row['comparison_type'],'reason':'GEOMETRY_UNAVAILABLE'});continue
        for role,s in sides.items(): used.add((role,s['page_number'],tuple(s['anchor_bbox_pdf'])))
        selected.append({'topic':row['comparison_type'],'sides':sides,'alternatives':alternatives,
            'pairing_status':'SINGLE_SIDED' if len(sides)<2 else 'MULTIPLE_CANDIDATES' if any(len(v)>1 for v in alternatives.values()) else 'CANDIDATE_PAIR',
            'unresolved_reasons':['ENGINEERING_APPLICABILITY_NOT_VERIFIED']+(['MISSING_RENDERABLE_SIDE'] if len(sides)<2 else [])})
    # Prefer real two-sided topics; retain a small single-sided result only when needed.
    selected.sort(key=lambda s:(len(s['sides'])<2,TOPICS.index(s['topic']) if s['topic'] in TOPICS else 100))
    root=Path(output_root).absolute()
    if any(p.is_symlink() for p in (root,*root.parents)):raise DemoError('SYMLINK_PATH')
    dest=root/dataset
    if dest.exists(): raise DemoError('OUTPUT_EXISTS_USE_FRESH_ROOT')
    if any(dest==workspace/s['source_path'] or dest in (workspace/s['source_path']).parents for s in sources.values()):raise DemoError('OUTPUT_CONTAINS_SOURCE')
    dest.mkdir(parents=True,mode=0o700)
    prepared=[]
    for choice in selected:
        side_records={}
        # Rendering folder identity precedes final sample ID to avoid circular image-path hashing.
        folder=identifier('crop-',{'dataset':dataset,'choice':choice,'config':asdict(config),'sources':sources})
        for role,s in choice['sides'].items():
            rendered=render_pdf_region(source_check(workspace,sources[role]),s['page_number'],dest/'samples'/folder/role,
                clip_bbox_pdf=s['crop_bbox_pdf'],config=RenderConfig(dpi=config.dpi,max_pixel_count=config.max_pixels),source_label=dataset+'/'+role)
            image=rendered.image_path
            if image.stat().st_size>config.max_image_bytes:raise DemoError('IMAGE_BYTE_BUDGET')
            side_records[role]={**s,'png_path':str(image.relative_to(dest)), 'png_sha256':sha256_file(image),
                'pixel_width':rendered.metadata.pixel_width,'pixel_height':rendered.metadata.pixel_height,
                'render':rendered.metadata.to_dict(), 'validation':{**s['validation'],'image_integrity':'PASS'}}
        body={**choice,'sides':side_records,'dataset_id':dataset,'project_id':pair['project_id']}
        prepared.append({'sample_id':identifier('sample-',body),**body})
    manifest=seal({'schema_version':1,'artifact_type':VERSION,'dataset_id':dataset,'project_id':pair['project_id'],
        'sources':sources,'samples':prepared,'config':asdict(config),'preparation_binding':code_binding(),
        'input_bindings':{str(p.relative_to(workspace)):sha256_file(p) for p in inputs},'omissions':omissions})
    save_json(dest/'manifest.json',manifest)
    validate_dataset(dest/'manifest.json',workspace=workspace,independent=True)
    write_review(dest,manifest)
    return manifest


def validate_side(manifest, side, role, directory, workspace, *, independent=False):
    source=manifest['sources'][role]; pdf=source_check(workspace,source)
    config=PreparationConfig(**manifest['config'])
    tokens,meta=page_tokens(pdf,source,side['page_number'])
    if side['source_role']!=role or any(side[k]!=v for k,v in meta.items()):raise DemoError('SOURCE_PAGE_CHANGED')
    box_ok(side['crop_bbox_pdf'],meta['page_width_points'],meta['page_height_points'])
    selected=[t for t in tokens if t.token_id in side['source_token_ids']]
    if len(selected)!=1 or side['source_token_ids']!=[selected[0].token_id]:raise DemoError('SOURCE_TOKEN_CHANGED')
    t=selected[0]
    if (side['anchor_text']!=t.text or side['source_text'] not in t.text or
        side['polygon_pdf']!=[list(p) for p in t.polygon_pdf] or
        side['anchor_bbox_pdf']!=bounds(t.polygon_pdf) or not inside(bounds(t.polygon_pdf),side['crop_bbox_pdf'])):
        raise DemoError('ANCHOR_NOT_CONTAINED')
    image=checked(directory,side['png_path'])
    _,_,w,h=region_pixel_geometry(side['crop_bbox_pdf'],config.dpi)
    if w*h>config.max_pixels or image.stat().st_size>config.max_image_bytes:raise DemoError('IMAGE_BUDGET')
    pix=fitz.Pixmap(str(image))
    if (pix.width,pix.height)!=(w,h) or (w,h)!=(side['pixel_width'],side['pixel_height']) or sha256_file(image)!=side['png_sha256']:
        raise DemoError('IMAGE_HASH_OR_DIMENSION_MISMATCH')
    if independent:
        with tempfile.TemporaryDirectory() as tmp:
            rerender=render_pdf_region(pdf,side['page_number'],tmp,clip_bbox_pdf=side['crop_bbox_pdf'],
                config=RenderConfig(dpi=config.dpi,max_pixel_count=config.max_pixels),source_label=manifest['dataset_id']+'/'+role,refresh=True)
            if sha256_file(rerender.image_path)!=side['png_sha256'] or digest(rerender.metadata.to_dict())!=digest(side['render']):
                raise DemoError('INDEPENDENT_RENDER_MISMATCH')
            if rerender.metadata.is_blank:raise DemoError('EMPTY_CROP')
    return image


def validate_dataset(path, *, workspace, independent=False):
    path=Path(path); directory=path.parent
    checked(directory,path.name)
    m=load_json(path);validate_manifest_shape(m)
    if m['preparation_binding']!=code_binding():raise DemoError('PREPARATION_CODE_CHANGED')
    for rel,h in m['input_bindings'].items():
        if sha256_file(checked(workspace,rel))!=h:raise DemoError('PREPARATION_INPUT_CHANGED')
    pair_paths=[rel for rel in m['input_bindings'] if rel.endswith('/document_pair_manifest.json')]
    if len(pair_paths)!=1 or not set(m['sources']).issubset(set(ROLES)):raise DemoError('PAIR_BINDING_REQUIRED')
    pair=load_json(checked(workspace,pair_paths[0]))
    if pair['project_id']!=m['project_id']:raise DemoError('PROJECT_BINDING_CHANGED')
    for role,source in m['sources'].items():
        if role not in pair or source.get('role')!=role or any(source.get(k)!=pair[role].get(k) for k in
                ('role','document_id','document_sha256','document_name','source_path','document_type')):
            raise DemoError('SOURCE_ROLE_BINDING_CHANGED')
        pdf=source_check(workspace,source)
        with fitz.open(pdf) as doc:
            if source.get('page_count')!=len(doc):raise DemoError('SOURCE_PAGE_COUNT_CHANGED')
    candidate_paths=[rel for rel in m['input_bindings'] if rel.endswith('/evidence_candidates.jsonl')]
    if len(candidate_paths)!=1:raise DemoError('CANDIDATE_BINDING_REQUIRED')
    candidates={c['candidate_id']:c for c in (json.loads(l) for l in checked(workspace,candidate_paths[0]).read_text().splitlines() if l)}
    for sample in m['samples']:
        if sample['dataset_id']!=m['dataset_id'] or sample['project_id']!=m['project_id']:raise DemoError('SAMPLE_DATASET_MISMATCH')
        for role,side in sample['sides'].items():
            refs=side['source_candidate_ids']
            if len(refs)!=1 or refs[0] not in candidates:raise DemoError('FABRICATED_CANDIDATE')
            expected=anchor(workspace,m['sources'][role],candidates[refs[0]],PreparationConfig(**m['config']))
            if any(digest(side.get(k))!=digest(v) for k,v in expected.items() if k!='validation'):
                raise DemoError('CANDIDATE_GEOMETRY_CHANGED')
            validate_side(m,side,role,directory,workspace,independent=independent)
    return m


def write_review(directory, manifest):
    parts=['<!doctype html><meta charset="utf-8"><title>TRACE-C local sample review</title>',
        '<h1>'+html.escape(manifest['dataset_id'])+'</h1>',
        '<p>Identity, native geometry and independent PNG rerender checks passed. Visual legibility and semantic pairing require human review. No engineering match or compliance conclusion.</p>']
    for s in manifest['samples']:
        parts.append('<h2>'+html.escape(s['topic'])+' — '+s['sample_id']+'</h2><p>'+s['pairing_status']+'</p>')
        for role,side in s['sides'].items():
            parts.append('<h3>'+role+'</h3><img style="max-width:95%;max-height:500px" src="'+html.escape(side['png_path'],quote=True)+'"><pre>'+html.escape(json.dumps({
                'source':manifest['sources'][role], 'page':side['page_number'],'crop':side['crop_bbox_pdf'],
                'rotation':side['page_rotation_degrees'],'token_ids':side['source_token_ids'],'candidate_ids':side['source_candidate_ids'],
                'validation':side['validation']},indent=2))+'</pre>')
    from src.ocr.checkpoints import _durable_write
    _durable_write(Path(directory)/'review.html','\n'.join(parts))
