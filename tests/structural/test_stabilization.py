"""Document-independent regression checks for the observed stabilization failures."""
import json
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz

from src.evidence.rules import RULES
from src.ocr.rendering import RenderConfig, RenderMetadata, render_pdf_page, render_pdf_region, sha256_file
from src.structural.context_assembly import assemble_page
from src.structural.router import BudgetExceeded
from tests.structural.test_context_assembly import token, select
from tests.structural import test_region_routing as routing_tests


class NativeTimeoutTests(unittest.TestCase):
    setUp=routing_tests.RoutingTests.setUp
    fixture=routing_tests.RoutingTests.fixture
    run_ocr=routing_tests.RoutingTests.run_ocr
    def test_native_survives_profile_timeout_and_resume(self):
        self.fixture('native')
        from src.structural import processing
        original=processing.bounded_call
        def timeout(factory,*args,**kwargs):
            if factory.kind=='profile':
                raise BudgetExceeded('REGION_TIMEOUT_BUDGET_EXHAUSTED')
            return original(factory,*args,**kwargs)
        with patch.object(processing,'bounded_call',side_effect=timeout):
            self.run_ocr('timeout')
        records=[json.loads(line) for line in (self.root/'timeout/ocr_tokens.jsonl').read_text().splitlines()]
        self.assertTrue(records)
        self.assertTrue(all(t['source']=='NATIVE_PDF_TEXT' for t in records))
        route=processing.read_artifact(self.root/'timeout/ocr_stages/routing/page-1.json')
        self.assertEqual(route['native_extraction']['status'],'PROCESSED')
        self.assertEqual(route['profiling']['status'],'FAILED')
        self.assertEqual(route['status'],'INCOMPLETE')
        self.run_ocr('resumed-timeout',resume='timeout')
        self.assertEqual((self.root/'timeout/ocr_tokens.jsonl').read_bytes(),
                         (self.root/'resumed-timeout/ocr_tokens.jsonl').read_bytes())

    def test_timeout_ids_are_page_bound_and_deterministic(self):
        self.fixture('native')
        with fitz.open(self.pdf) as doc:
            doc.fullcopy_page(0)
            doc.save(self.root/'two.pdf')
        self.pdf=self.root/'two.pdf'
        from src.ingestion.document_pair import create_structural_input
        self.input=create_structural_input(self.pdf,project_id='synthetic',workspace=self.root)
        from src.structural import processing
        with patch.object(processing,'bounded_call',side_effect=BudgetExceeded('TIMEOUT')):
            self.run_ocr('a')
            self.run_ocr('b')
        ids=[]
        for number in (1,2):
            a=processing.read_artifact(self.root/f'a/ocr_stages/routing/page-{number}.json')
            b=processing.read_artifact(self.root/f'b/ocr_stages/routing/page-{number}.json')
            ids.append(a['regions'][0]['region_id'])
            self.assertEqual(a['regions'][0]['region_id'],b['regions'][0]['region_id'])
        self.assertEqual(len(set(ids)),2)

    def test_large_sheet_automatic_region_ocr(self):
        self.fixture('mixed')
        # Increase page extent without changing the small embedded image.
        with fitz.open(self.pdf) as doc:
            doc[0].set_mediabox(fitz.Rect(0,0,2592,1728))
            doc.save(self.root/'large.pdf')
        self.pdf=self.root/'large.pdf'
        from src.ingestion.document_pair import create_structural_input
        self.input=create_structural_input(self.pdf,project_id='synthetic',workspace=self.root)
        self.run_ocr('large')
        manifests=[json.loads(l) for l in (self.root/'large/ocr_stages/render_manifest.jsonl').read_text().splitlines()]
        self.assertTrue(manifests)
        m=RenderMetadata.from_dict(json.loads(Path(manifests[0]['metadata_path']).read_text()))
        self.assertLess(m.pixel_width*m.pixel_height,16_000_000)
        self.assertEqual(m.page_width_points,2592)
        self.assertIsNotNone(m.clip_bbox_pdf)
        records=[json.loads(l) for l in (self.root/'large/ocr_tokens.jsonl').read_text().splitlines()]
        self.assertTrue(any(t['source']=='OCR' for t in records))

    def test_nonzero_clip_origin_interrupt_resume_preserves_observations(self):
        self.fixture('native')
        doc=fitz.open();page=doc.new_page(width=2592,height=1728)
        raster=fitz.open();r=raster.new_page(width=20,height=30)
        r.insert_text((2,15),'A',fontsize=10)
        image=r.get_pixmap().tobytes('png');raster.close()
        for x in (300,500):
            page.insert_image(fitz.Rect(x,300,x+20,330),stream=image)
        self.pdf=self.root/'offset.pdf';doc.save(self.pdf);doc.close()
        from src.ingestion.document_pair import create_structural_input
        self.input=create_structural_input(self.pdf,project_id='synthetic',workspace=self.root)
        self.run_ocr('baseline-offset')
        from src.structural import resources
        original=resources.bounded_call
        completed=[]
        def interrupt(factory,method,args,kwargs,budget):
            if method=='process_tile':
                if completed:raise KeyboardInterrupt()
                completed.append(kwargs['tile_id'])
            return original(factory,method,args,kwargs,budget)
        with patch.object(resources,'bounded_call',side_effect=interrupt),self.assertRaises(KeyboardInterrupt):
            self.run_ocr('interrupted-offset')
        repeated=[]
        def observe(factory,method,args,kwargs,budget):
            if method=='process_tile':repeated.append(kwargs['tile_id'])
            return original(factory,method,args,kwargs,budget)
        with patch.object(resources,'bounded_call',side_effect=observe):
            self.run_ocr('resumed-offset',resume='interrupted-offset')
        self.assertFalse(set(completed)&set(repeated))
        self.assertEqual(len(completed),1)
        self.assertEqual(len(repeated),1)
        for name in ('ocr_tokens.jsonl','ocr_stages/primary_page_results.jsonl'):
            self.assertEqual((self.root/'baseline-offset'/name).read_bytes(),
                             (self.root/'resumed-offset'/name).read_bytes())
        record=json.loads((self.root/'resumed-offset/ocr_stages/render_manifest.jsonl').read_text().splitlines()[0])
        metadata=RenderMetadata.from_dict(json.loads(Path(record['metadata_path']).read_text()))
        self.assertGreater(metadata.pixel_origin[0],0)
        self.assertGreater(metadata.pixel_origin[1],0)


class ClipTests(unittest.TestCase):
    def test_rotations_pixels_content_roundtrip_cache_and_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for rotation in (0,90,180,270):
                doc=fitz.open();page=doc.new_page(width=2592,height=1728)
                page.draw_rect(fitz.Rect(60,60,90,90),fill=(0,0,0))
                page.set_rotation(rotation);pdf=root/f'{rotation}.pdf';doc.save(pdf);doc.close()
                with fitz.open(pdf) as source:
                    bounds=fitz.Rect(50,50,100,100)*source[0].rotation_matrix
                    expected=source[0].get_pixmap(matrix=fitz.Matrix(300/72,300/72),clip=bounds,alpha=False)
                config=RenderConfig(max_pixel_count=500000)
                rendered=render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=list(bounds),config=config)
                m=rendered.metadata
                self.assertEqual((m.pixel_width,m.pixel_height),(expected.width,expected.height))
                actual=fitz.Pixmap(str(rendered.image_path))
                self.assertEqual(actual.samples,expected.samples)
                self.assertGreater(m.ink_fraction,0)
                self.assertFalse(m.is_blank)
                for point in (bounds.tl,bounds.br,(bounds.tl+bounds.br)/2):
                    original=tuple(point)
                    back=m.transform.pixel_to_pdf_point(m.transform.pdf_to_pixel_point(original))
                    for a,b in zip(original,back):self.assertAlmostEqual(a,b,places=9)
                self.assertEqual(RenderMetadata.from_dict(m.to_dict()),m)
                self.assertEqual(m.document_sha256,sha256_file(pdf))
                self.assertTrue(render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=list(bounds),config=config).cache_hit)
                data=m.to_dict();data['pixel_origin']=[0,0]
                with self.assertRaises(ValueError):RenderMetadata.from_dict(data)
                rendered.image_path.write_bytes(b'corrupted')
                repaired=render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=list(bounds),config=config)
                self.assertFalse(repaired.cache_hit)
                self.assertEqual(repaired.metadata.image_sha256,m.image_sha256)
                changed=render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=[bounds.x0,bounds.y0,bounds.x1-1,bounds.y1],config=config)
                self.assertNotEqual(changed.metadata.render_id,m.render_id)
                with self.assertRaises(ValueError):render_pdf_page(pdf,1,root/'full',config=config)

    def test_region_cache_cannot_satisfy_a_full_page_request(self):
        from src.ocr.rendering import _load_cache
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pdf=root/'source.pdf';doc=fitz.open();doc.new_page();doc.save(pdf);doc.close()
            config=RenderConfig()
            rendered=render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=[20,20,50,50],config=config)
            m=rendered.metadata
            arguments=dict(image_path=rendered.image_path,metadata_path=rendered.metadata_path,
                render_id=m.render_id,document_sha256=m.document_sha256,source_identity=m.source_pdf,
                page_number=1,page_rotation_degrees=0,page_width_points=m.page_width_points,
                page_height_points=m.page_height_points,config=config)
            self.assertIsNone(_load_cache(**arguments))
            self.assertIsNotNone(_load_cache(**arguments,clip_bbox_pdf=m.clip_bbox_pdf))

    def test_boundary_and_budget_preflight(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pdf=root/'source.pdf';doc=fitz.open();doc.new_page();doc.save(pdf);doc.close()
            with patch.object(fitz.Page,'get_pixmap',side_effect=AssertionError('must not render')):
                for box in ([-1,0,10,10],[0,0,0,1],[0,0,595,842]):
                    with self.assertRaises(ValueError):render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=box,config=RenderConfig(max_pixel_count=1000))
            rendered=render_pdf_region(pdf,1,root/'cache',clip_bbox_pdf=[0,0,10.1,10.1])
            self.assertEqual(rendered.metadata.pixel_origin,(0,0))
            self.assertEqual(rendered.metadata.pixel_width,43)


class ContinuationTests(unittest.TestCase):
    def assemble(self,lines,rotation=0):
        text=' '.join(value for value,_,_ in lines)
        source=token('block',text,action='NATIVE_NOT_SCORED')
        source.update(source='NATIVE_PDF_TEXT',engine='native_pdf_text',confidence=None,model_name=None,model_version=None)
        details=[]
        matrix=fitz.Matrix(rotation)
        for index,(value,x,y) in enumerate(lines):
            poly=[tuple(fitz.Point(a,b)*matrix) for a,b in ((x,y),(x+90,y),(x+90,y+10),(x,y+10))]
            xs,ys=zip(*poly)
            details.append({'token_id':'block','text':value,'bbox_pdf':[min(xs),min(ys),max(xs),max(ys)],
                'polygon_pdf':poly,'source_block_line_index':index,'normalized_character_start':0,
                'normalized_character_end':len(value)})
        return assemble_page([source],native_lines=details)

    def test_separate_cells_columns_numeric_lists_and_schedules(self):
        for rotation in (0,90,180,270):
            for lines in ([('3000',0,0),('12',120,0),('24',240,0)],
                          [('12 inches',0,0),('24 inches',0,15)],
                          [('Member F1',0,0),('Member F2',140,15)]):
                result=self.assemble(lines,rotation)
                self.assertFalse(select(result,'CONTINUES','SUPPORTED'))
                self.assertTrue(select(result,'CONTINUES','UNRESOLVED'))

    def test_valid_notes_all_rotations(self):
        for rotation in (0,90,180,270):
            result=self.assemble([('1. Footings shall be placed at a depth of',0,0),
                ('not less than 12 inches,',10,15),('unless otherwise noted.',10,30)],rotation)
            self.assertEqual(len(select(result,'CONTINUES','SUPPORTED')),2)
            self.assertIn('unless',select(result,'NOTE_BLOCK')[0]['data']['text'])


class RevisionTests(unittest.TestCase):
    def test_revision_marker_boundaries(self):
        rule=next(r for r in RULES if r.kind=='revision_reference')
        regex=re.compile(rule.pattern,re.I)
        for text in ('REVISIONS DATE','REVISIONARY','prerevision A','Revision label', 'S','Rev. DATE'):
            self.assertIsNone(regex.search(text),text)
        for text,value in (('Revision A','A'),('Rev.B','B'),('revision no. 12','12'),('Revision: C','C')):
            self.assertEqual(regex.search(text).group('number'),value)

    def test_extraction_and_grounding_reject_heading_substring(self):
        from tests.evidence.test_evidence import fixture
        from src.evidence.extract_evidence import extract_candidate
        from src.evidence.grounding import verify_claim
        for text in ('REVISIONS DATE','unrelated S','Revision heading'):
            candidate,tokens=fixture(text,'reference',role='structural')
            self.assertFalse(any(r['status']=='FOUND' and r['kind']=='revision_reference'
                for r in extract_candidate(candidate,tokens)))
            legitimate,source_tokens=fixture('Revision S','reference',role='structural')
            forged=next(r for r in extract_candidate(legitimate,source_tokens) if r['status']=='FOUND')
            self.assertFalse(verify_claim(forged,text,tokens))
        candidate,tokens=fixture('Rev. A','reference',role='structural')
        self.assertTrue(any(r['status']=='FOUND' and r['value']=='A'
            for r in extract_candidate(candidate,tokens)))
