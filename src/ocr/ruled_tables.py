"""Detected closed ruled cells, never inferred from flattened table text.

The existing primary OCR observations retain text/confidence/engine/coordinates.
OpenCV supplies only visible cell topology. Unclosed grids and cross-cell readings
remain unstructured. No OCR or table model is downloaded by this module.
"""
from dataclasses import replace
import hashlib
import json

import pymupdf as fitz

from .regions import TableCell


def assign_ruled_cells(image_path, tokens, transform, region, *, pixel_offset=(0, 0), max_pixels=4_000_000):
    import cv2
    import numpy as np
    from .pp_structure_backend import _png_dimensions
    width, height = _png_dimensions(image_path)
    if width * height > max_pixels:
        raise ValueError('Ruled table crop exceeds pixel budget')
    pix = fitz.Pixmap(str(image_path))
    image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_RGB2GRAY)
    ink = cv2.threshold(gray, 190, 255, cv2.THRESH_BINARY_INV)[1]
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(30,width//30),1)))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1,max(20,height//25))))
    grid = cv2.bitwise_or(horizontal, vertical)
    contours, hierarchy = cv2.findContours(grid, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    groups = {}
    if hierarchy is not None:
        for index, contour in enumerate(contours):
            parent = int(hierarchy[0][index][3])
            x,y,w,h = cv2.boundingRect(contour)
            if parent < 0 or w < 25 or h < 15:
                continue
            if cv2.contourArea(contour) < .9*(w-1)*(h-1):
                continue
            groups.setdefault(parent, []).append((x,y,x+w-1,y+h-1))
    cells, assigned = [], {}
    def edges(values):
        result = []
        for v in sorted(values):
            if not result or v-result[-1] > 8:
                result.append(v)
        return result
    for parent, boxes in sorted(groups.items()):
        xs,ys = edges([b[i] for b in boxes for i in (0,2)]),edges([b[i] for b in boxes for i in (1,3)])
        if len(boxes) < 4 or len(xs) < 3 or len(ys) < 3:
            continue
        table_id = 'table-ruled-' + hashlib.sha256(json.dumps([region.region_id,boxes],sort_keys=True).encode()).hexdigest()[:20]
        page_boxes=[]
        descriptors=[]
        for box in boxes:
            x0,y0,x1,y1=box
            col,endcol=(min(range(len(xs)),key=lambda i:abs(xs[i]-v)) for v in (x0,x1))
            row,endrow=(min(range(len(ys)),key=lambda i:abs(ys[i]-v)) for v in (y0,y1))
            if endcol<=col or endrow<=row:
                continue
            ox,oy=pixel_offset
            polygon=transform.pixel_to_pdf_polygon(((x0+ox,y0+oy),(x1+ox,y0+oy),(x1+ox,y1+oy),(x0+ox,y1+oy)))
            page_boxes.append((min(p[0] for p in polygon),min(p[1] for p in polygon),max(p[0] for p in polygon),max(p[1] for p in polygon)))
            descriptors.append((row,col,endrow-row,endcol-col,polygon))
        membership={i:[] for i in range(len(descriptors))}
        for token in tokens:
            if token.table_id or token.region_id != region.region_id:
                continue
            b=token.bbox_pdf
            # Require the complete token to lie in exactly one detected cell.
            matches=[i for i,c in enumerate(page_boxes) if c[0]-.75<=b[0] and c[1]-.75<=b[1]
                     and b[2]<=c[2]+.75 and b[3]<=c[3]+.75]
            if len(matches)!=1 or token.token_id in assigned:
                continue
            i=matches[0]
            row,col,rs,cs,_=descriptors[i]
            assigned[token.token_id]=replace(token,table_id=table_id,table_row_index=row,table_column_index=col,
                                             table_row_span=rs,table_column_span=cs)
            membership[i].append(token)
        for i,(row,col,rs,cs,polygon) in enumerate(descriptors):
            source=sorted(membership[i],key=lambda t:(t.bbox_pdf[1],t.bbox_pdf[0],t.token_id))
            cells.append(TableCell(f'cell-{table_id}-{row}-{col}',table_id,region.region_id,region.document_id,
                                   region.page_number,row,col,rs,cs,' '.join(t.text for t in source),polygon,
                                   tuple(t.token_id for t in source)))
    warnings=() if cells else ('NO_CLOSED_RULED_GRID',)
    if any(t.token_id not in assigned for t in tokens):
        warnings+=('UNASSIGNED_TABLE_TEXT_REMAINS_REVIEW_ONLY',)
    return tuple(assigned.get(t.token_id,t) for t in tokens),tuple(cells),warnings
