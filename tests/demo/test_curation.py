"""Source-only curated campaign: synthetic PDFs, no cloud/model execution."""
import copy
from dataclasses import replace
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import pymupdf as fitz
import tests.demo.test_backend as fixtures
from src.demo.contracts import DemoError,load_json,save_json,seal,identifier
from src.demo.samples import prepare_dataset,validate_dataset,page_tokens
from src.demo_library.ranking import CurationConfig,rank_text,choose
from src.demo_library.context import expand,vector_tables
from src.demo_library.campaign import prepare,validate,plan,capabilities,load_inputs
from src.ocr.rendering import sha256_file


class RankingTests(unittest.TestCase):
    def test_parameter_outranks_keyword_overlap(self):
        strong=rank_text('Allowable bearing pressure 1500 psf, when below engineered fill.', ['bearing_capacity'])
        weak=rank_text('See bearing inspection, recreation and conservation sheets.', ['bearing_capacity'])
        self.assertGreater(strong['score'],weak['score']);self.assertTrue(weak['rejection_reasons'])

    def test_reference_and_index_rejected(self):
        for text in ('S1.01 SEISMIC SHEET INDEX', 'See bearing table.', 'Recreation and conservation coordination'):
            self.assertTrue(rank_text(text,['bearing_capacity','seismic_parameters'])['rejection_reasons'])

    def test_units_and_condition_are_literal_spans(self):
        text='Allowable bearing pressure 1500 psf unless disturbed soil.'
        r=rank_text(text,['bearing_capacity']);self.assertTrue(r['unit_observations']);self.assertTrue(r['conditions'])
        for field in ('unit_observations','conditions','scope_cues'):
            for hit in r[field]:self.assertEqual(text[slice(*hit['span'])],hit['text'])
        self.assertEqual(r['evidence_status'],'PREPARATION_ONLY_NOT_EXTRACTED')

    def test_duplicate_concepts_do_not_boost(self):
        self.assertEqual(rank_text('Allowable bearing pressure 1500 psf.',['bearing_capacity']),
            rank_text('Allowable bearing pressure 1500 psf.',['bearing_capacity']*3))

    def test_no_cross_source_value_matching(self):
        a={'key':'a','dataset_id':'a','role':'structural','context':{'layout_extent':'FULL_NATIVE_BLOCK'},'ranking':{'score':60}}
        b={**a,'key':'b','role':'geotechnical'}
        self.assertEqual(choose([a,b],CurationConfig()),choose([b,a],CurationConfig()))

    def test_invalid_config(self):
        for kw in ({'max_samples':6},{'padding_points':float('nan')},{'max_pixels':0},{'dpi':600}):
            with self.assertRaises((ValueError,TypeError)):CurationConfig(**kw)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.catalog=fixtures.fixture(self.root);self.output=self.root/'curated'
        self.ms=prepare(self.root,self.output,catalog=self.catalog)
        self.path=self.output/'oaks/manifest.json'

    def mutate(self,fn):
        m=load_json(self.path);fn(m)
        for s in m['samples']:s['sample_id']=identifier('curated-sample-',{k:v for k,v in s.items() if k!='sample_id'})
        save_json(self.path,seal({k:v for k,v in m.items() if k!='integrity_sha256'}))
        cp=self.output/'campaign.json';c=load_json(cp);c['manifests']['oaks']=sha256_file(self.path)
        save_json(cp,seal({k:v for k,v in c.items() if k!='integrity_sha256'}))

    def side(self):return next(iter(load_json(self.path)['samples'][0]['sides'].values()))

    def test_independent_validation(self):
        result=validate(self.output,workspace=self.root)
        self.assertEqual(result['validated_crops'],3);self.assertEqual(result['cloud_requests'],0)

    def test_deterministic_generation_and_history_preservation(self):
        old={str(p):sha256_file(p) for p in self.output.rglob('*') if p.is_file()}
        other=prepare(self.root,self.root/'second',catalog=self.catalog)
        self.assertEqual(self.ms,other)
        self.assertEqual(old,{str(p):sha256_file(p) for p in self.output.rglob('*') if p.is_file()})
        with self.assertRaises(DemoError):prepare(self.root,self.output,catalog=self.catalog)

    def test_config_changes_ids(self):
        other=prepare(self.root,self.root/'second',catalog=self.catalog,config=CurationConfig(padding_points=20))
        self.assertNotEqual(self.ms[0]['samples'][0]['sample_id'],other[0]['samples'][0]['sample_id'])

    def test_no_network_and_no_engine_execution(self):
        with patch.object(socket.socket,'connect',side_effect=AssertionError('network forbidden')):
            prepare(self.root,self.root/'offline',catalog=self.catalog)
        for s in self.ms[0]['samples']:
            self.assertFalse(s['engineering_verified']);self.assertEqual(s['association_status'],'UNRESOLVED')
            for side in s['sides'].values():
                self.assertEqual(side['capability_assessment']['cloud_authorization'],'NOT_AUTHORIZED')
                self.assertFalse(side['capability_assessment']['models_successfully_run_claimed'])

    def test_legacy_reader_fails_closed_new_extension_and_v1_still_valid(self):
        with self.assertRaises(DemoError):validate_dataset(self.path,workspace=self.root)
        m=prepare_dataset(self.root,self.root/'legacy','oaks',catalog=self.catalog)
        self.assertEqual(m,validate_dataset(self.root/'legacy/oaks/manifest.json',workspace=self.root,independent=True))

    def test_source_modification(self):
        with (self.root/'structural.pdf').open('ab') as f:f.write(b'changed')
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_changed_source_candidate_binding(self):
        p=self.root/'existing/evidence_candidates.jsonl';p.write_text(p.read_text()+'\n')
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_bad_hash_and_missing_image(self):
        p=self.path.parent/self.side()['png_path'];p.write_bytes(b'not png')
        with self.assertRaises(Exception):validate(self.output,workspace=self.root)
        p.unlink()
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_rehashed_changed_png_does_not_replace_source_render(self):
        side=self.side();image=self.path.parent/side['png_path'];pix=fitz.Pixmap(str(image))
        pix.set_pixel(0,0,(0,0,0));pix.save(str(image))
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values())).update(png_sha256=sha256_file(image)))
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_symlink_escape(self):
        p=self.path.parent/self.side()['png_path'];p.rename(self.root/'other.png');p.symlink_to(self.root/'other.png')
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_rehashed_fabricated_tokens(self):
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values()))['context']['source_token_ids'].append('invented'))
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_rehashed_geometry(self):
        self.mutate(lambda m:next(iter(m['samples'][0]['sides'].values()))['context']['crop_bbox_pdf'].__setitem__(0,-1))
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_promotion_rejected(self):
        self.mutate(lambda m:m['samples'][0].update(comparison_ready=True))
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_duplicate_samples_rejected(self):
        self.mutate(lambda m:m['samples'].append(copy.deepcopy(m['samples'][0])))
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_diagnostic_tampering(self):
        p=self.output/'selection_diagnostics.json';p.write_text('{}')
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_code_binding_change_rejected(self):
        with patch('src.demo_library.campaign.binding',return_value={'changed':True}):
            with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_gallery_and_unresolved_status(self):
        gallery=(self.output/'oaks/review.html').read_text()
        self.assertIn('<img src=',gallery);self.assertIn('Owner review pending',gallery);self.assertIn('UNRESOLVED',gallery)
        self.assertTrue((self.output/'selection_diagnostics.json').is_file())

    def test_duplicate_source_geometry_deduplicated(self):
        cp=self.root/'existing/evidence_candidates.jsonl'
        cs=[json.loads(line) for line in cp.read_text().splitlines()]
        extra=copy.deepcopy(cs[0]);extra['candidate_id']='additional-source-reference';cs.append(extra)
        cp.write_text(''.join(json.dumps(c)+'\n' for c in cs))
        _,items,_=plan(self.root,CurationConfig(),self.catalog)
        identities=[(i['role'],i['page_number'],i['context']['anchor_bbox_pdf']) for i in items]
        self.assertEqual(len(identities),len({str(i) for i in identities}))

    def test_duplicate_candidate_ids_fail_closed(self):
        cp=self.root/'existing/evidence_candidates.jsonl';line=cp.read_text().splitlines()[0]
        cp.write_text(cp.read_text()+line+'\n')
        with self.assertRaises(DemoError):plan(self.root,CurationConfig(),self.catalog)

    def test_rehashed_config_incompatibility(self):
        self.mutate(lambda m:m['config'].update(padding_points=20))
        with self.assertRaises(DemoError):validate(self.output,workspace=self.root)

    def test_gallery_escapes_untrusted_text(self):
        from src.demo_library.campaign import write_gallery
        m=copy.deepcopy(self.ms[0]);m['samples'][0]['topic']='<script>unsafe</script>'
        write_gallery(self.output/'oaks',m)
        content=(self.output/'oaks/review.html').read_text()
        self.assertNotIn('<script>unsafe</script>',content);self.assertIn('&lt;script&gt;',content)

    def test_missing_document_side(self):
        p=self.root/'existing/separated_documents/document_pair_manifest.json';pair=load_json(p);pair.pop('structural');save_json(p,pair)
        cpath=self.root/'existing/evidence_candidates.jsonl'
        cs=[json.loads(line) for line in cpath.read_text().splitlines()]
        cpath.write_text(''.join(json.dumps(c)+'\n' for c in cs if c['document_id']==pair['geotechnical']['document_id']))
        ms=prepare(self.root,self.root/'geo_only',catalog=self.catalog)
        self.assertTrue(all(set(s['sides'])=={'geotechnical'} for s in ms[0]['samples']))
        validate(self.root/'geo_only',workspace=self.root)

    def test_budget_exhaustion_no_fake_samples(self):
        with self.assertRaises(DemoError):prepare(self.root,self.root/'too_small',catalog=self.catalog,config=CurationConfig(max_pixels=1))
        self.assertFalse((self.root/'too_small').exists())


class GeometryTests(unittest.TestCase):
    def test_all_rotations_independent_rerender(self):
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);cat=fixtures.fixture(root,rotation)
                ms=prepare(root,root/'curated',catalog=cat)
                self.assertTrue(ms[0]['samples']);validate(root/'curated',workspace=root)
                self.assertTrue(all(side['page']['page_rotation_degrees']==rotation for s in ms[0]['samples'] for side in s['sides'].values()))

    def test_grid_context_and_incomplete_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);pdf=root/'table.pdf';doc=fitz.open();p=doc.new_page()
            for y in (50,90,130):p.draw_line((40,y),(400,y))
            for x in (40,220,400):p.draw_line((x,50),(x,130))
            p.insert_text((50,75),'Footing ID');p.insert_text((230,75),'Pressure (psf)')
            p.insert_text((50,115),'F1');p.insert_text((230,115),'1500')
            doc.save(pdf);doc.close()
            source={'document_id':'synthetic','document_name':'table.pdf','document_type':'STRUCTURAL_PLAN','document_sha256':sha256_file(pdf)}
            ts,meta=page_tokens(pdf,source,1);anchor=next(t for t in ts if '1500' in t.text)
            with fitz.open(pdf) as doc:tables,limit=vector_tables(doc[0],CurationConfig())
            self.assertTrue(tables)
            context=expand(anchor,ts,meta,CurationConfig(),tables,limit)
            self.assertEqual(context['layout_extent'],'FULL_VECTOR_GRID_VISIBLE');self.assertEqual(context['context_relationships_created'],0)
            limited=expand(anchor,ts,meta,CurationConfig(max_pixels=200000),tables,limit)
            self.assertEqual(limited['layout_extent'],'TABLE_CONTEXT_INCOMPLETE')

    def test_connected_context_without_association_and_unrelated_column(self):
        from types import SimpleNamespace
        def token(id,text,box):return SimpleNamespace(token_id=id,text=text,bbox_pdf=box,polygon_pdf=[[box[0],box[1]],[box[2],box[1]],[box[2],box[3]],[box[0],box[3]]])
        a=token('a','Minimum pressure 1500 psf unless',[20,20,250,30])
        b=token('b','disturbed soil is encountered.',[20,35,250,45]);c=token('c','Different footing requirement.',[300,35,500,45])
        meta={'page_width_points':600,'page_height_points':700}
        context=expand(a,[a,b,c],meta,CurationConfig())
        self.assertIn('b',context['context_token_ids']);self.assertNotIn('c',context['context_token_ids']);self.assertEqual(context['context_relationships_created'],0)
        huge=token('d','unless another condition',[20,35,500,600])
        incomplete=expand(a,[a,huge],meta,CurationConfig(max_pixels=1000000))
        self.assertIn('NOTE_CONTINUATION_BUDGET',incomplete['limitations'])

    def test_new_numbered_note_not_continuation(self):
        from types import SimpleNamespace
        a=SimpleNamespace(token_id='a',text='Requirement unfinished',bbox_pdf=[20,20,250,30],polygon_pdf=[[20,20],[250,20],[250,30],[20,30]])
        b=SimpleNamespace(token_id='b',text='2. Different note.',bbox_pdf=[20,35,250,45],polygon_pdf=[[20,35],[250,35],[250,45],[20,45]])
        context=expand(a,[a,b],{'page_width_points':600,'page_height_points':700},CurationConfig(padding_points=0))
        self.assertNotIn('b',context['context_token_ids'])
