"""Synthetic routing mechanics. No private PDFs or real OCR/model inference."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz

from src.ingestion.document_pair import create_structural_input
from src.ocr.checkpoints import CheckpointError, Checkpoints
from src.ocr.integration import IntegratedOCRConfig, run_pair_ocr
from src.ocr.paddle_backend import PaddleOCRBackend
from src.ocr.rendering import render_pdf_page
from src.ocr.tiling import TileConfig
from src.structural.processing import read_artifact
from src.structural.profiler import merge_boxes, profile_page
from src.structural.resources import bounded_call
from src.structural.router import BudgetExceeded, RoutingPolicy, RunBudget, route_page
from src.structural.run_diagnostics import prepare_run
from src.evidence.extract_evidence import extract_run
from tests.ocr.test_integration import records


NATIVE = 'GENERAL STRUCTURAL NOTES: Foundation construction shall use allowable bearing pressure of 2,000 psf.'


class Predictor:
    def predict(self, input):
        p = fitz.Pixmap(input)
        box = [[10,10],[min(80,p.width-2),10],[min(80,p.width-2),min(30,p.height-2)],[10,min(30,p.height-2)]]
        return [{'res':{'dt_polys':[box],'dt_scores':[.98],'rec_polys':[box],
                        'rec_scores':[.99],'rec_texts':['Controlled annotation']}}]


class CriticalPredictor(Predictor):
    def predict(self,input):
        data=super().predict(input)
        data[0]['res']['rec_texts']=['24 inches']
        return data


def critical_backend():
    return PaddleOCRBackend(predictor=CriticalPredictor())


def secondary_conflict():
    from tests.ocr.test_run_secondary_ocr import FakeBackend
    return FakeBackend('28 inches')


class EmptyPredictor:
    def predict(self, input):
        return [{'res':{'dt_polys':[],'dt_scores':[],'rec_polys':[],
                        'rec_scores':[],'rec_texts':[]}}]


def backend():
    return PaddleOCRBackend(predictor=Predictor())


def empty_backend():
    return PaddleOCRBackend(predictor=EmptyPredictor())


class QuickWork:
    def process(self):
        return {'completed':True}


def quick_work():
    return QuickWork()


class SlowWork:
    def process(self):
        time.sleep(2)


def slow_work():
    return SlowWork()


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdf = self.root/'synthetic.pdf'
        (self.root/'benchmarks/ocr').mkdir(parents=True)
        (self.root/'benchmarks/ocr/benchmark_manifest.csv').write_text('document_sha256,split\n')
        self.config = IntegratedOCRConfig(secondary='none',routing=RoutingPolicy())

    def fixture(self, kind='mixed', rotation=0):
        doc=fitz.open()
        page=doc.new_page(width=240,height=180)
        if kind in ('native','mixed','vector'):
            page.insert_textbox(fitz.Rect(8,8,232,60),NATIVE,fontsize=8)
        if kind in ('raster','mixed','overlap'):
            image=fitz.open()
            ip=image.new_page(width=100,height=40)
            ip.insert_text((4,22),'Raster annotation',fontsize=9)
            png=ip.get_pixmap().tobytes('png')
            box=fitz.Rect(0,0,240,180) if kind=='raster' else fitz.Rect(80,90,180,130)
            page.insert_image(box,stream=png,keep_proportion=False)
            if kind=='overlap':
                page.insert_image(fitz.Rect(110,95,210,135),stream=png,keep_proportion=False)
            image.close()
        if kind=='vector':
            for v in (80,110,140):
                page.draw_line((v,90),(v,150))
            for h in (90,120,150):
                page.draw_line((80,h),(140,h))
        if kind=='sparse':
            page.insert_text((10,30),'Sparse label')
        page.set_rotation(rotation)
        doc.save(self.pdf)
        doc.close()
        self.input=create_structural_input(self.pdf,project_id='synthetic',workspace=self.root)

    def profile(self, policy=None):
        source={'project_id':'synthetic','document_id':self.input.structural.document_id,
                'document_sha256':self.input.structural.document_sha256,'source_path':'synthetic.pdf','sheet':None}
        with fitz.open(self.pdf) as doc:
            return profile_page(doc[0],source,policy or self.config.routing,self.config.selection)

    def run_ocr(self,name='run',config=None,resume=None,factory=backend):
        output=self.root/name
        result=run_pair_ocr(self.input,output,workspace=self.root,config=config or self.config,
            cache_root=self.root/'cache',primary_factory=factory,resume_from=self.root/resume if resume else None)
        return result,read_artifact(output/'ocr_stages/routing/page-1.json')

    def test_native_reliability_no_ocr_and_no_render(self):
        self.fixture('native')
        summary,route=self.run_ocr()
        self.assertEqual(summary['ocr_page_count'],0)
        self.assertEqual(route['resources']['inference_attempts'],0)
        self.assertEqual(route['resources']['rendered_pixels'],0)
        self.assertTrue(all(r['methods']==['NATIVE_TEXT'] for r in route['regions']))
        self.assertTrue(all(r['source_token_ids'] for r in route['regions']))

    def test_raster_is_unknown_until_observation_and_fallback_explicit(self):
        self.fixture('raster')
        summary,route=self.run_ocr()
        self.assertEqual(summary['ocr_page_count'],1)
        self.assertTrue(route['plan']['full_page_fallback'])
        r=next(r for r in route['regions'] if r['origin']=='FULL_PAGE_FALLBACK')
        self.assertEqual(r['reason_codes'],['RASTER_DOMINATES_PAGE'])
        self.assertFalse(r['signals']['text_presence_verified'])
        self.assertFalse(route['plan']['engineering_completeness_verified'])

    def test_mixed_preserves_native_and_targets_padded_raster_gap(self):
        self.fixture()
        _,route=self.run_ocr()
        self.assertFalse(route['plan']['full_page_fallback'])
        self.assertTrue(route['plan']['profile']['native_text_reliable'])
        gap=next(r for r in route['regions'] if r['origin']=='RASTER_GAP')
        self.assertEqual(gap['bbox_pdf'],[62.,72.,198.,148.])
        self.assertEqual(gap['processing_status'],'PROCESSED')
        tokens=records(self.root/'run/ocr_tokens.jsonl')
        self.assertEqual({t['source'] for t in tokens},{'NATIVE_PDF_TEXT','OCR'})
        self.assertLess(route['resources']['inference_pixels'],route['resources']['rendered_pixels'])

    def test_overlap_merges_deterministically_and_one_crop(self):
        self.fixture('overlap')
        p=self.profile()
        gaps=[r for r in p['regions'] if r['origin']=='RASTER_GAP']
        self.assertEqual(len(gaps),1)
        self.assertEqual(p,self.profile())
        with fitz.open(self.pdf) as doc:
            boxes=[[2,2,20,20],[15,15,30,30]]
            self.assertEqual(merge_boxes(boxes,3,doc[0]),merge_boxes(list(reversed(boxes)),3,doc[0]))
        _,first=self.run_ocr('first')
        _,second=self.run_ocr('second')
        self.assertEqual(first['plan_id'],second['plan_id'])
        self.assertEqual(first['resources']['inference_attempts'],1)
        self.assertEqual((self.root/'first/ocr_tokens.jsonl').read_bytes(),(self.root/'second/ocr_tokens.jsonl').read_bytes())

    def test_rotation_crop_roundtrip_and_source_polygons(self):
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation):
                self.pdf=self.root/f'rotate-{rotation}.pdf'
                self.fixture(rotation=rotation)
                _,route=self.run_ocr(f'run-{rotation}')
                render=render_pdf_page(self.pdf,1,self.root/'render-check')
                for r in route['regions']:
                    for point in r['polygon_pdf']:
                        self.assertGreaterEqual(min(point),0)
                        q=render.metadata.transform.pixel_to_pdf_point(render.metadata.transform.pdf_to_pixel_point(point))
                        self.assertAlmostEqual(point[0],q[0],places=6)
                        self.assertAlmostEqual(point[1],q[1],places=6)
                self.assertEqual(route['plan']['profile']['page_rotation_degrees'],rotation)

    def test_blank_is_deferred_without_guessing_text_or_coverage(self):
        self.fixture('blank')
        _,route=self.run_ocr()
        self.assertEqual(route['resources']['inference_attempts'],0)
        self.assertEqual(route['status'],'INCOMPLETE')
        self.assertTrue(route['regions'][0]['signals']['blank_candidate'])

    def test_zero_token_probe_retains_unresolved_raster_gap(self):
        self.fixture()
        _,route=self.run_ocr(factory=empty_backend)
        gap=next(r for r in route['regions'] if r['origin']=='RASTER_GAP')
        self.assertEqual(gap['processing_status'],'INCOMPLETE')
        self.assertIn('NO_TEXT_OBSERVED_TEXT_PRESENCE_UNKNOWN',gap['reason_codes'])
        self.assertEqual(route['status'],'INCOMPLETE')

    def test_vector_grid_is_not_assumed_text_or_semantic_table(self):
        self.fixture('vector')
        _,route=self.run_ocr()
        grid=next(r for r in route['regions'] if r['origin']=='VECTOR_GRID')
        self.assertEqual(grid['methods'],['TABLE_TOPOLOGY'])
        self.assertFalse(grid['signals']['table_semantics_verified'])
        self.assertEqual(grid['processing_status'],'DEFERRED')
        self.assertEqual(route['resources']['inference_attempts'],0)
        self.assertEqual(route['status'],'INCOMPLETE')

    def test_native_sparse_unknown_requests_explicit_full_page_probe(self):
        self.fixture('sparse')
        plan=route_page(self.profile(),self.config.routing)
        self.assertTrue(plan['full_page_fallback'])
        self.assertIn('TARGETED_COVERAGE_INSUFFICIENT',plan['regions'][-1]['reason_codes'])

    def test_disabled_fallback_and_unauthorized_ocr_remain_visible(self):
        self.fixture('raster')
        plan=route_page(self.profile(),replace(self.config.routing,full_page_fallback=False))
        self.assertFalse(plan['full_page_fallback'])
        plan=route_page(self.profile(),self.config.routing,permitted=False)
        self.assertFalse(plan['full_page_fallback'])
        self.assertTrue(all(r['processing_status']=='DEFERRED' for r in plan['regions']))

    def test_profile_region_limit_keeps_unknown_coverage_record(self):
        self.fixture()
        p=self.profile(replace(self.config.routing,max_regions=1))
        self.assertEqual(len(p['regions']),1)
        self.assertEqual(p['regions'][0]['origin'],'PROFILE_LIMIT')

    def test_render_pixel_budget_prevents_raster_allocation(self):
        self.fixture()
        config=replace(self.config,routing=replace(self.config.routing,max_render_pixels=100))
        summary,route=self.run_ocr(config=config)
        self.assertEqual(route['resources']['rendered_pixels'],0)
        self.assertEqual(summary['ocr_page_count'],0)
        self.assertIn('RENDER_PIXEL_BUDGET_EXHAUSTED',next(r for r in route['regions'] if r['origin']=='RASTER_GAP')['reason_codes'])

    def test_crop_pixel_budget_defers_oversized_target(self):
        self.fixture()
        _,route=self.run_ocr(config=replace(self.config,routing=replace(self.config.routing,max_crop_pixels=100)))
        gap=next(r for r in route['regions'] if r['origin']=='RASTER_GAP')
        self.assertEqual(gap['processing_status'],'DEFERRED')
        self.assertIn('CROP_PIXEL_BUDGET_EXHAUSTED',gap['reason_codes'])

    def test_call_pixel_and_runtime_limits_are_explicit(self):
        for policy,action,reason in (
            (RoutingPolicy(max_regions=1),lambda b:(b.reserve(1),b.reserve(1)),'REGION_COUNT'),
            (RoutingPolicy(max_total_pixels=1),lambda b:b.reserve(2),'PIXEL'),
            (RoutingPolicy(max_seconds=.001),lambda b:(time.sleep(.01),b.reserve(1)),'RUNTIME')):
            with self.subTest(reason=reason),self.assertRaisesRegex(BudgetExceeded,reason):
                action(RunBudget(policy))

    def test_worker_timeout_is_enforced_and_terminated(self):
        start=time.monotonic()
        with self.assertRaisesRegex(BudgetExceeded,'REGION_TIMEOUT'):
            bounded_call(slow_work,'process',(),{},RunBudget(RoutingPolicy(region_seconds=1)))
        self.assertLess(time.monotonic()-start,1.5)

    def test_worker_resident_memory_limit_is_enforced(self):
        with self.assertRaisesRegex(BudgetExceeded,'MEMORY'):
            bounded_call(slow_work,'process',(),{},RunBudget(RoutingPolicy(max_memory_mb=1)))

    def test_interrupt_resume_reuses_crops_and_preserves_tokens_provenance(self):
        self.fixture('raster')
        config=replace(self.config,tiles=TileConfig(tile_width=300,tile_height=200,overlap_x=40,overlap_y=40),
            routing=replace(self.config.routing,max_regions=100,max_crop_pixels=60000,max_total_pixels=10_000_000))
        _,base=self.run_ocr('baseline',config=config)
        original=__import__('src.structural.resources',fromlist=['bounded_call']).bounded_call
        completed=[]
        def interrupt(factory,method,args,kwargs,budget,**options):
            if method=='process_tile':
                if len(completed)==2:
                    raise KeyboardInterrupt()
                completed.append(kwargs['tile_id'])
            return original(factory,method,args,kwargs,budget,**options)
        with patch('src.structural.resources.bounded_call',side_effect=interrupt),self.assertRaises(KeyboardInterrupt):
            self.run_ocr('interrupted',config=config)
        self.assertEqual(read_artifact(self.root/'interrupted/ocr_stages/routing/page-1.json')['status'],'INTERRUPTED')
        calls=[]
        def observe(factory,method,args,kwargs,budget,**options):
            if method=='process_tile':
                calls.append(kwargs['tile_id'])
            return original(factory,method,args,kwargs,budget,**options)
        with patch('src.structural.resources.bounded_call',side_effect=observe):
            _,resumed=self.run_ocr('resumed',config=config,resume='interrupted')
        self.assertFalse(set(completed)&set(calls))
        self.assertEqual(base['resources']['inference_attempts'],len(calls)+len(completed))
        self.assertEqual((self.root/'baseline/ocr_tokens.jsonl').read_bytes(),(self.root/'resumed/ocr_tokens.jsonl').read_bytes())
        self.assertEqual((self.root/'baseline/ocr_stages/primary_page_results.jsonl').read_bytes(),(self.root/'resumed/ocr_stages/primary_page_results.jsonl').read_bytes())

    def test_policy_change_rejects_page_checkpoint(self):
        self.fixture()
        self.run_ocr()
        with self.assertRaisesRegex(CheckpointError,'binding'):
            self.run_ocr('resumed',config=replace(self.config,routing=replace(self.config.routing,context_padding_points=20)),resume='run')

    def test_routing_artifact_missing_or_corrupt_rejects_resume(self):
        self.fixture()
        self.run_ocr()
        path=self.root/'run/ocr_stages/routing/page-1.json'
        saved=path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(CheckpointError,'missing or corrupted'):
            self.run_ocr('missing',resume='run')
        path.write_bytes(saved)
        path.write_text(path.read_text().replace('PROCESSED','FORGED'))
        with self.assertRaisesRegex(CheckpointError,'missing or corrupted'):
            self.run_ocr('corrupted',resume='run')

    def test_source_and_model_code_bindings_are_not_weakened(self):
        self.fixture()
        self.run_ocr()
        original=self.input.structural.document_sha256
        self.pdf.write_bytes(self.pdf.read_bytes()+b'\n% modified source')
        with self.assertRaisesRegex(ValueError,'source hash'):
            self.run_ocr('changed',resume='run')
        store=Checkpoints(self.root/'saved',{'routing_policy':self.config.routing.policy_id})
        store.save('key',{'tokens':[]},reusable=True)
        for field in ('code','runtime'):
            resumed=Checkpoints(self.root/f'changed-{field}',store.policy,resume=store.output)
            getattr(resumed,field)['changed']='new-model-or-code-version'
            with self.assertRaisesRegex(CheckpointError,'binding'):
                resumed.load('key')
        self.assertEqual(self.input.structural.document_sha256,original)

    def test_routing_diagnostics_reproducible_missing_and_corrupt_artifacts(self):
        self.fixture('native')
        self.run_ocr()
        output=self.root/'run'
        extract_run(output,output/'normalized_evidence',workspace=self.root)
        first=prepare_run(output,workspace=self.root)
        self.assertEqual(first,prepare_run(output,workspace=self.root))
        routed=[r for r in first['manifest'] if 'routing_policy_id' in r]
        self.assertTrue(routed)
        self.assertTrue(first['coverage']['routing_pages'][0]['native_text_reliable'])
        self.assertFalse(first['coverage']['routing_pages'][0]['engineering_completeness_verified'])
        self.assertTrue(all(r['source_citations_available'] for r in routed))
        path=output/'ocr_stages/routing/page-1-outcome.json'
        content=path.read_bytes()
        path.unlink()
        result=prepare_run(output,workspace=self.root)
        self.assertEqual(result['diagnostic_status'],'INCOMPLETE')
        self.assertIn('ocr_stages/routing/page-1-outcome.json',result['coverage']['missing_artifacts'])
        path.write_bytes(content+b' ')
        with self.assertRaisesRegex(ValueError,'corrupted'):
            prepare_run(output,workspace=self.root)

    def test_legacy_config_has_no_routing_setting_or_sidecar(self):
        self.fixture('native')
        run_pair_ocr(self.input,self.root/'legacy',workspace=self.root,
            config=IntegratedOCRConfig(secondary='none'),cache_root=self.root/'cache')
        summary=json.loads((self.root/'legacy/ocr_run_summary.json').read_text())
        self.assertNotIn('routing',summary['settings'])
        self.assertFalse((self.root/'legacy/ocr_stages/routing').exists())

    def test_legacy_outputs_match_baseline_integration(self):
        # Load the merged Phase 2A orchestrator without changing the Git checkout.
        source=subprocess.run(['git','show','5e8fbee:src/ocr/integration.py'],check=True,capture_output=True,text=True).stdout
        name='src.ocr._phase2a_baseline'
        module=type(sys)(name)
        module.__package__='src.ocr'
        sys.modules[name]=module
        self.addCleanup(lambda:sys.modules.pop(name,None))
        exec(compile(source,'phase2a_baseline.py','exec'),module.__dict__)
        for kind in ('native','raster','mixed'):
            with self.subTest(kind=kind):
                self.pdf=self.root/f'{kind}.pdf'
                self.fixture(kind)
                output=self.root/f'parity-{kind}'
                module.run_pair_ocr(self.input,output,workspace=self.root,
                    config=module.IntegratedOCRConfig(secondary='none'),cache_root=self.root/'cache',primary_factory=backend)
                extract_run(output,output/'normalized_evidence',workspace=self.root)
                evidence={p.name:p.read_bytes() for p in (output/'normalized_evidence').iterdir() if p.is_file()}
                expected={p.name:p.read_bytes() for p in output.iterdir() if p.is_file()}
                run_pair_ocr(self.input,output,workspace=self.root,overwrite=True,
                    config=IntegratedOCRConfig(secondary='none'),cache_root=self.root/'cache',primary_factory=backend)
                self.assertEqual(expected,{p.name:p.read_bytes() for p in output.iterdir() if p.is_file()})
                extract_run(output,output/'normalized_evidence',workspace=self.root,overwrite=True)
                self.assertEqual(evidence,{p.name:p.read_bytes() for p in (output/'normalized_evidence').iterdir() if p.is_file()})

    def test_reader_disagreement_preserves_review_decisions(self):
        self.fixture()
        output=self.root/'disagreement'
        config=replace(self.config,secondary='doctr')
        run_pair_ocr(self.input,output,workspace=self.root,config=config,
            cache_root=self.root/'cache',primary_factory=critical_backend,secondary_factory=secondary_conflict)
        comparisons=records(output/'ocr_stages/secondary/ocr_comparisons.jsonl')
        self.assertTrue(comparisons)
        self.assertEqual(comparisons[0]['review_action'],'REVIEW')
        self.assertEqual(comparisons[0]['reason_code'],'SECONDARY_DID_NOT_CONFIRM')
        primary=[t for t in records(output/'ocr_tokens.jsonl') if t['source']=='OCR' and t['hypothesis_role']=='PRIMARY']
        self.assertTrue(all(t['review_action']=='REVIEW' for t in primary))
        self.assertEqual(read_artifact(output/'ocr_stages/routing/page-1-outcome.json')['resources']['inference_attempts'],2)

    def test_text_near_image_edge_is_included_in_context_crop(self):
        self.fixture()
        changed=self.root/'edge.pdf'
        with fitz.open(self.pdf) as doc:
            doc[0].insert_text((72,88),'UNIT',fontsize=6)
            doc.save(changed)
        self.pdf=changed
        self.input=create_structural_input(changed,project_id='synthetic',workspace=self.root)
        _,route=self.run_ocr()
        box=next(r['bbox_pdf'] for r in route['regions'] if r['origin']=='RASTER_GAP')
        self.assertLessEqual(box[0],72)
        self.assertLessEqual(box[1],88)
        self.assertGreaterEqual(box[2],180)
        self.assertGreaterEqual(box[3],130)

    def test_corrupt_raw_crop_checkpoint_rejected_without_inference(self):
        self.fixture()
        self.run_ocr()
        saved=self.root/'run/ocr_stages/checkpoints/tiles'
        path=next(p for p in saved.glob('*.json') if 'tokens' in json.loads(p.read_text())['body']['result'])
        value=json.loads(path.read_text())
        value['body']['result']['tokens'][0]['text']='tampered'
        path.write_text(json.dumps(value))
        # Force page-stage revalidation to reach the durable crop layer.
        page_store=self.root/'run/ocr_stages/checkpoints/pages'
        for p in page_store.glob('*.json'):
            value=json.loads(p.read_text())
            value['body']['reusable']=False
            import hashlib
            value['sha256']=hashlib.sha256(json.dumps(value['body'],sort_keys=True).encode()).hexdigest()
            p.write_text(json.dumps(value))
        with patch('src.structural.resources.BoundedBackend.process_tile',side_effect=AssertionError('must not infer')),self.assertRaisesRegex(CheckpointError,'integrity mismatch'):
            self.run_ocr('resumed',resume='run')

    def test_weight_binding_change_rejected(self):
        model=self.root/'models'
        model.mkdir()
        weight=model/'controlled.pth'
        weight.write_bytes(b'synthetic weight bytes')
        store=Checkpoints(self.root/'saved',{},weight_roots=(model,))
        store.save('key',{},reusable=True)
        weight.write_bytes(b'changed synthetic weight bytes')
        resumed=Checkpoints(self.root/'resumed',{},resume=store.output,weight_roots=(model,))
        with self.assertRaisesRegex(CheckpointError,'binding'):
            resumed.load('key')

    def test_profile_budget_exhaustion_remains_source_bound_and_visible(self):
        self.fixture()
        with patch('src.structural.processing.bounded_call',side_effect=BudgetExceeded('REGION_TIMEOUT')):
            _,route=self.run_ocr()
        self.assertEqual(route['status'],'INCOMPLETE')
        self.assertEqual(route['regions'][0]['origin'],'PROFILE_LIMIT')
        self.assertIn('REGION_TIMEOUT',route['regions'][0]['reason_codes'])

    def test_invalid_policy_and_routing_config_rejected(self):
        for value in (-1,0,float('nan')):
            with self.assertRaises(ValueError):
                RoutingPolicy(max_seconds=value)
        with self.assertRaises(ValueError):
            IntegratedOCRConfig(routing={})

    def test_bounded_table_topology_records_geometry_without_associations(self):
        self.fixture('vector')
        _,route=self.run_ocr(config=replace(self.config,enable_tables=True,table_backend='ruled'))
        grid=next(r for r in route['regions'] if r['origin']=='VECTOR_GRID')
        self.assertEqual(grid['processing_status'],'PROCESSED')
        self.assertEqual(len(grid['topology']['cells']),4)
        self.assertFalse(grid['topology']['associations_verified'])
        self.assertTrue(all(not c['token_ids'] and not c['text'] for c in grid['topology']['cells']))
        self.assertEqual(route['resources']['inference_attempts'],0)
        self.assertEqual(route['resources']['processing_attempts'],1)
        self.assertEqual(route['status'],'INCOMPLETE')

    def test_cli_requires_explicit_opt_in(self):
        from src.pipeline.run_structural import main
        import contextlib
        import io
        args=['--structural','synthetic.pdf','--project-id','synthetic','--output','synthetic-output']
        with patch('src.pipeline.run_structural.run_structural',return_value={}) as run,contextlib.redirect_stdout(io.StringIO()):
            main(args)
            self.assertIsNone(run.call_args.kwargs['routing'])
            main(args+['--region-routing','--routing-max-regions','8'])
            self.assertEqual(run.call_args.kwargs['routing'].max_regions,8)

    def test_fallback_region_count_budget_records_all_deferred_tiles(self):
        self.fixture('raster')
        config=replace(self.config,tiles=TileConfig(tile_width=300,tile_height=200,overlap_x=40,overlap_y=40),
            routing=replace(self.config.routing,max_regions=2,max_crop_pixels=60000))
        _,route=self.run_ocr(config=config)
        fallback=next(r for r in route['regions'] if r['origin']=='FULL_PAGE_FALLBACK')
        self.assertEqual(route['resources']['inference_attempts'],2)
        self.assertEqual(fallback['processing_status'],'INCOMPLETE')
        self.assertIn('REGION_COUNT_BUDGET_EXHAUSTED',fallback['reason_codes'])
        self.assertEqual(route['status'],'INCOMPLETE')
        journals=[json.loads(p.read_text())['body']['result'] for p in (self.root/'run/ocr_stages/checkpoints/tiles').glob('*.json')]
        journal=next(j for j in journals if j.get('schema')=='TRACE_C_TILE_PAGE_STATE_V1')
        self.assertTrue(journal['deferred_tile_ids'])
        self.assertEqual(journal['state'],'INCOMPLETE')

    def test_profile_item_limit_discloses_uninspected_layout(self):
        self.fixture('vector')
        p=self.profile(replace(self.config.routing,max_profile_items=2))
        self.assertTrue(any(r['origin']=='PROFILE_LIMIT' for r in p['regions']))

    def test_accelerator_routing_rejected_instead_of_claiming_ram_budget(self):
        from src.ocr.paddle_backend import PaddleOCRConfig
        with self.assertRaisesRegex(ValueError,'CPU'):
            replace(self.config,paddle=PaddleOCRConfig(device='gpu:0'))

    def test_parent_directory_symlink_is_rejected(self):
        directory=self.root/'actual'
        directory.mkdir()
        link=self.root/'link'
        link.symlink_to(directory,target_is_directory=True)
        with self.assertRaisesRegex(CheckpointError,'symlink'):
            read_artifact(link/'route.json')

    def test_stalled_result_transport_cannot_bypass_deadline(self):
        from multiprocessing.connection import Connection
        original=Connection.recv
        def stalled(connection):
            time.sleep(2)
            return original(connection)
        start=time.monotonic()
        with patch.object(Connection,'recv',stalled),self.assertRaisesRegex(BudgetExceeded,'REGION_TIMEOUT'):
            bounded_call(quick_work,'process',(),{},RunBudget(RoutingPolicy(region_seconds=1)))
        self.assertLess(time.monotonic()-start,1.5)
