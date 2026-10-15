"""Source geometry for crop context only; no header/cell or scope relationships."""
import inspect
import re
import pymupdf as fitz

from src.demo.contracts import bounds,inside,box_ok,DemoError
from src.ocr.rendering import region_pixel_geometry


def padded(box,meta,pad):
    return [max(0,box[0]-pad),max(0,box[1]-pad),
        min(meta['page_width_points'],box[2]+pad),min(meta['page_height_points'],box[3]+pad)]


def union(boxes):
    return [min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]


def fits(box,meta,config):
    box_ok(box,meta['page_width_points'],meta['page_height_points'])
    _,_,w,h=region_pixel_geometry(box,config.dpi)
    return w*h<=config.max_pixels


def vector_tables(page,config):
    # The line finder temporarily resets rotation internally. Its returned-frame
    # behavior varies by runtime; preserve correctness by limiting this probe to 0.
    if page.rotation:return [],'ROTATED_TABLE_LOCALIZATION_UNSUPPORTED'
    paths=page.get_drawings()
    if len(paths)>config.max_vector_paths:return [],'VECTOR_PROBE_BUDGET'
    kwargs={'paths':paths}
    if 'use_layout' in inspect.signature(page.find_tables).parameters:kwargs['use_layout']=False
    finder=page.find_tables(**kwargs)
    if finder is None:return [],'VECTOR_TABLE_PROBE_FAILED'
    return [list(t.bbox) for t in finder.tables[:32] if t.row_count>=2 and t.col_count>=2],None


def expand(anchor_token,tokens,meta,config,tables=(),table_limit=None):
    base=bounds(anchor_token.polygon_pdf)
    crop=padded(base,meta,config.padding_points)
    if not fits(crop,meta,config):raise DemoError('ANCHOR_PIXEL_BUDGET')
    selected=[anchor_token];extent='FULL_NATIVE_BLOCK';reasons=[];grid=None
    overlapping=[t for t in tables if fitz.Rect(t).intersects(fitz.Rect(base))]
    if overlapping:
        grid=min(overlapping,key=lambda b:(fitz.Rect(b).get_area(),b))
        proposal=padded(union([base,grid]),meta,config.padding_points)
        if fits(proposal,meta,config):crop=proposal;extent='FULL_VECTOR_GRID_VISIBLE'
        else:extent='TABLE_CONTEXT_INCOMPLETE';reasons.append('FULL_GRID_EXCEEDS_PIXEL_BUDGET')
    elif table_limit:reasons.append(table_limit)
    # Include a preceding unfinished source block only when the anchor literally
    # begins with continuation wording and shares a column. This expands viewing
    # context, not evidence applicability or a supported note relationship.
    if re.match(r'(?i)^(?:and|or|unless|except|provided|whichever)\b',anchor_token.text):
        preceding=[]
        for t in tokens:
            b=bounds(t.polygon_pdf)
            if t is anchor_token or not 0<=base[1]-b[3]<=config.continuation_gap:continue
            if abs(b[2]-base[2])<=12 and abs(b[0]-base[0])<=48 and not re.search(r'[.;:!?]$',t.text.rstrip()):preceding.append(t)
        if preceding:
            t=max(preceding,key=lambda t:t.bbox_pdf[3])
            proposal=union([crop,padded(bounds(t.polygon_pdf),meta,config.padding_points)])
            if fits(proposal,meta,config):selected.append(t);crop=proposal;extent='CONNECTED_SOURCE_CONTEXT_VISIBLE'
            else:reasons.append('PRECEDING_CONTEXT_BUDGET')
    # Include connected continuation geometry for viewing, never attach its claims.
    for _ in range(config.max_context_blocks-1):
        last=max(selected,key=lambda t:t.bbox_pdf[3]);box=bounds(last.polygon_pdf)
        following=[]
        for t in tokens:
            b=bounds(t.polygon_pdf)
            if t in selected or not 0<=b[1]-box[3]<=config.continuation_gap:continue
            overlap=max(0,min(b[2],box[2])-max(b[0],box[0]))/max(1,min(b[2]-b[0],box[2]-box[0]))
            unfinished=not re.search(r'[.;:!?]$',last.text.rstrip())
            connected=unfinished or bool(re.match(r'(?i)^(?:unless|except|provided|whichever|and|or)\b',t.text))
            numbered=bool(re.match(r'^\s*(?:\d+[.)]|[a-z]\.)\s',t.text))
            if overlap>=.75 and (abs(b[0]-box[0])<=12 or (abs(b[0]-box[0])<=48 and abs(b[2]-box[2])<=12)) and connected and not numbered:following.append(t)
        if not following:break
        t=min(following,key=lambda t:(t.bbox_pdf[1],t.token_id))
        proposal=union([crop,padded(bounds(t.polygon_pdf),meta,config.padding_points)])
        if not fits(proposal,meta,config):reasons.append('NOTE_CONTINUATION_BUDGET');break
        selected.append(t);crop=proposal
        if extent=='FULL_NATIVE_BLOCK':extent='CONNECTED_SOURCE_CONTEXT_VISIBLE'
    # Complete any source block intersecting the captured grid, if bounded. This
    # preserves actual header/unit text without claiming its row/cell applicability.
    if grid and extent=='FULL_VECTOR_GRID_VISIBLE':
        for t in tokens:
            if fitz.Rect(t.bbox_pdf).intersects(fitz.Rect(grid)):
                proposal=union([crop,padded(bounds(t.polygon_pdf),meta,config.padding_points)])
                if fits(proposal,meta,config):crop=proposal
                else:reasons.append('GRID_TEXT_BLOCK_EXTENDS_BEYOND_BUDGET');extent='TABLE_CONTEXT_INCOMPLETE'
    included=[t for t in tokens if inside(bounds(t.polygon_pdf),crop)]
    partial=[t.token_id for t in tokens if not inside(bounds(t.polygon_pdf),crop) and fitz.Rect(t.bbox_pdf).intersects(fitz.Rect(crop))]
    if partial:reasons.append('NEIGHBOR_TEXT_PARTIALLY_VISIBLE')
    if not re.search(r'[.;!?]$',anchor_token.text.rstrip()) and extent=='FULL_NATIVE_BLOCK':reasons.append('NOTE_TERMINATION_OR_LAYOUT_UNCERTAIN')
    return {'crop_bbox_pdf':crop,'anchor_bbox_pdf':base,'source_token_ids':[anchor_token.token_id],
        'context_token_ids':sorted(t.token_id for t in included),'omitted_partial_token_ids':sorted(partial),
        'layout_extent':extent,'vector_grid_bbox_pdf':grid,'limitations':sorted(set(reasons)),
        'association_status':'UNRESOLVED','engineering_conditions_complete':False,
        'context_relationships_created':0}
