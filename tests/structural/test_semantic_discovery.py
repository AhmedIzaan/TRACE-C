"""Open-world positives and false-association negatives, entirely offline."""
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import pymupdf as fitz

from src.structural.context_assembly import assemble_page
from src.structural.context_schema import canonical, identifier
from src.structural.semantic_observations import from_context, observation, from_visual, validate_observations
from src.structural.semantic_schema import DiscoveryConfig, validate_record, validate_bundle
from src.structural.discovery import discover
from src.structural.relations import link
from src.structural.run_discovery import emit_discovery, validate_discovery, convert_v1, FILES
from src.pipeline.run_structural import run_structural
from src.ocr.checkpoints import CheckpointError
from tests.structural.test_context_assembly import token, cell, schedule
from tests.structural import test_context_assembly as context_fixtures

SOURCE = {'document_id': 'document-artificial', 'document_sha256': 'a'*64, 'page_number': 1,
          'coordinate_frame': 'ROTATED_PAGE_POINTS', 'page_width_points': 600.,
          'page_height_points': 600., 'page_rotation_degrees': 0}


def inputs(text=None, tokens=None):
    tokens = tokens if tokens is not None else [token('source', text)]
    return from_context(assemble_page(tokens), SOURCE)


def candidates(text=None, tokens=None):
    obs = inputs(text, tokens)
    records = discover(obs)
    validate_bundle(records, link(records, obs), obs)
    return records


class DiscoveryTests(unittest.TestCase):
    def test_unseen_labels_are_open_world(self):
        for label in ('Interlaminar relaxation allowance', 'Unlisted geometric flutter', 'Adhesion parameter'):
            c = candidates(label+': 2.75 kPa')[0]
            self.assertEqual(c['predicate']['raw_text'], label)
            self.assertIsNone(c['predicate']['canonical'])
            self.assertEqual(c['normalized_value']['values'], ['2.75'])
            self.assertEqual(c['association_status'], 'UNRESOLVED')

    def test_exact_decimal_and_grouping(self):
        c = candidates('Compressive strength: 3,000.25 psi')[0]
        self.assertEqual(c['raw_value'], '3,000.25 psi')
        self.assertEqual(c['normalized_value']['values'], ['3000.25'])

    def test_scientific_notation_exact_decimal(self):
        c=candidates('Novel modulus: 1e-3 kPa')[0]
        self.assertEqual(c['normalized_value']['values'],['0.001'])

    def test_excessive_exponent_stops_before_large_allocation(self):
        with self.assertRaises(ValueError):candidates('Novel modulus: 1e999999999 kPa')

    def test_malformed_grouping_not_partial_numbers(self):
        self.assertEqual(candidates('Tolerance: 12,34 psi'),[])

    def test_sheet_identifier_not_numeric_quantity(self):
        self.assertEqual(candidates('SEE DETAIL D, SHEET L-2.53'),[])

    def test_labels_do_not_cross_complete_source_lines(self):
        ts=[token('a','Outlet concrete collar in wall'),token('b','EXISTING GRATE 12 in',y=25)]
        cs=candidates(tokens=ts)
        self.assertEqual(cs[0]['predicate']['raw_text'],'EXISTING GRATE')

    def test_pressure_units_are_distinct(self):
        for unit in ('psf', 'psi', 'kPa', 'MPa'):
            self.assertEqual(candidates('Novel pressure: 3000 '+unit)[0]['unit']['normalized'], unit)

    def test_inches_feet_mm_distinct(self):
        for unit, normalized in [('inches','in'), ('ft','ft'), ('mm','mm'), ('"','in'), ("'",'ft')]:
            self.assertEqual(candidates('Width: 12 '+unit)[0]['unit']['normalized'], normalized)

    def test_percent_decimal_preserved(self):
        c = candidates('Slope: 4.5%')[0]
        self.assertEqual(c['raw_value'], '4.5%')
        self.assertEqual(c['unit']['normalized'], '%')

    def test_missing_unit_is_not_assumed(self):
        c = candidates('Unexpected rigidity: 12')[0]
        self.assertIsNone(c['unit'])
        self.assertIn('EXPLICIT_UNIT_MISSING', c['unresolved_reasons'])

    def test_no_numeric_value_invented(self):
        self.assertEqual(candidates('See engineer for allowable bearing pressure.'), [])

    def test_nonnumeric_material_specification(self):
        c = candidates('Material specification: galvanized steel.')[0]
        self.assertEqual(c['raw_value'], 'galvanized steel.')
        self.assertIsNone(c['normalized_value'])

    def test_min_max_nominal_qualifiers_local(self):
        for qualifier in ('Minimum', 'Maximum', 'Nominal', 'not less than', 'not more than'):
            c = candidates(qualifier+' depth: 12 in')[0]
            self.assertEqual(c['qualifier'][0]['text'], qualifier)

    def test_min_max_not_propagated_across_semicolon(self):
        cs = candidates('Maximum pressure 3000 psi; minimum pressure 2000 psi.')
        self.assertEqual({c['qualifier'][0]['text'].lower() for c in cs}, {'maximum','minimum'})
        for c in cs:
            self.assertEqual(len(c['qualifier']), 1)

    def test_range_exact_endpoints(self):
        c = candidates('Clearance: 12-24 mm')[0]
        self.assertEqual(c['normalized_value'], {'kind': 'RANGE', 'values': ['12','24']})

    def test_reversed_range_unresolved(self):
        c = candidates('Clearance: 24-12 mm')[0]
        self.assertIsNone(c['normalized_value'])
        self.assertIn('REVERSED_RANGE', c['unresolved_reasons'])

    def test_tolerance_no_calculation(self):
        c = candidates('Construction tolerance: 12 ± 0.5 mm')[0]
        self.assertEqual(c['normalized_value'], {'kind': 'TOLERANCE', 'values': ['12','0.5']})

    def test_fraction_exact_rational_no_float(self):
        c = candidates('Gap: 1/3 in')[0]
        self.assertEqual(c['normalized_value'], {'kind': 'RATIONAL', 'values': ['1','3']})

    def test_zero_denominator_unresolved(self):
        self.assertIsNone(candidates('Gap: 1/0 in')[0]['normalized_value'])

    def test_member_dimensions_are_not_one_scalar(self):
        c = candidates('Beam B1: dimensions 12 x 24 in')[0]
        self.assertEqual(c['normalized_value']['kind'], 'DIMENSIONS')
        self.assertEqual(c['component_reference']['identifier_text'], 'B1')

    def test_reinforcement_not_attached_to_nearby_footing(self):
        cs = candidates(tokens=[token('r','#4 @ 18" O.C.'), token('f','Footing F9',y=25)])
        self.assertEqual(len(cs), 1)
        self.assertIsNone(cs[0]['component_reference'])
        self.assertIn('#4 @', cs[0]['raw_text'])

    def test_explicit_component_supported_only_as_proposal(self):
        c = candidates('Footing F1: minimum embedment 12 in')[0]
        self.assertEqual(c['association_status'], 'SUPPORTED')
        self.assertEqual(c['evidence_status'], 'REVIEW_REQUIRED')
        self.assertFalse(c['comparison_ready'])

    def test_unrelated_component_mention_not_applicability(self):
        c = candidates('Clearance 12 in near footing F2')[0]
        self.assertIsNone(c['component_reference'])

    def test_two_components_remain_competing(self):
        c = candidates('Beam B1 and footing F2: depth 12 in')[0]
        self.assertEqual(c['association_status'], 'COMPETING')

    def test_wrong_reader_state_never_upgraded(self):
        for action in ('ABSTAIN', 'REVIEW', 'UNCHECKED'):
            c = candidates(tokens=[token('a','Footing F1: depth 12 in',action=action)])[0]
            self.assertEqual(c['association_status'], 'REVIEW')
            self.assertNotEqual(c['evidence_status'], 'FOUND')

    def test_explicit_general_scope_is_retained(self):
        c=candidates('All footings shall have minimum depth 12 in')[0]
        self.assertEqual(c['subject'],'All footings')
        self.assertIsNone(c['component_reference']['identifier_text'])

    def test_conflicting_explicit_values_not_selected(self):
        obs=inputs(tokens=[token('a','Footing F1: depth 12 in'),token('b','Footing F1: depth 24 in',y=50)])
        rs=link(discover(obs),obs)
        self.assertTrue(any(r['kind']=='COMPETING_REQUIREMENTS' and r['association_status']=='COMPETING' for r in rs))

    def test_nonprimary_doctr_observations_require_review(self):
        # docTR is preserved as an independent reader, never made primary by discovery.
        t=token('d','Depth 12 in',action='REVIEW');t.update(engine='doctr',hypothesis_role='SECONDARY')
        from src.structural.semantic_observations import observation
        o=observation(t['text'],SOURCE,t['polygon_pdf'],method='DOCTR',citations=[t],
            upstream_id=t['token_id'],state='REVIEW',provenance={'engine':'doctr','hypothesis_role':'SECONDARY'})
        cs=discover([o]);self.assertEqual(cs[0]['evidence_status'],'REVIEW_REQUIRED')
        self.assertEqual(cs[0]['provenance']['reader_provenance']['hypothesis_role'],'SECONDARY')

    def test_multiline_conditions_and_negations_retained(self):
        cs = candidates(tokens=[token('a','1. Footings shall not be placed at a depth of'),
            token('b','less than 12 inches, unless otherwise noted.',y=25)])
        self.assertEqual(len(cs), 1)
        self.assertIn('shall not',cs[0]['raw_text'])
        self.assertIn('\n',cs[0]['raw_text'])
        self.assertEqual(cs[0]['conditions'][0]['text'],'unless otherwise noted.')

    def test_unrelated_note_cannot_supply_condition(self):
        cs = candidates(tokens=[token('a','Depth 12 inches.'),token('b','unless concrete grade 60.',y=25)])
        depth = next(c for c in cs if c['raw_value']=='12 inches')
        self.assertEqual(depth['conditions'], [])

    def test_schedule_header_row_and_unit_supported(self):
        for c in candidates(tokens=schedule()):
            self.assertEqual(c['subject'], 'F1')
            self.assertEqual(c['unit']['normalized'], 'in')
            self.assertEqual(c['predicate']['type'], 'SOURCE_HEADER_CHAIN')

    def test_multilevel_header_chain_preserved(self):
        cs = candidates(tokens=schedule(multilevel=True))
        self.assertTrue(all('Dimensions /' in c['predicate']['raw_text'] for c in cs))

    def test_wrong_column_unit_does_not_transfer(self):
        ts = [cell('f','F1',1,0),cell('v','12',1,1),cell('h','Width (in)',0,2)]
        c = candidates(tokens=ts)[0]
        self.assertIsNone(c['unit'])
        self.assertIn('TABLE_HEADER_UNRESOLVED', c['unresolved_reasons'])

    def test_adjacent_schedules_not_linked(self):
        cs = candidates(tokens=schedule()+[cell('g','F9',1,0,table='other'),cell('v','8',1,1,table='other')])
        c = next(c for c in cs if c['raw_value']=='8')
        self.assertIsNone(c['unit'])

    def test_row_specific_footnote_scope(self):
        ts=schedule();ts[3]['text']='F1*'
        ts.append(cell('note','* Minimum applies only if specified.',2,0,column_span=3))
        obs=inputs(tokens=ts);cs=discover(obs);rs=link(cs,obs)
        supported=[r for r in rs if r['kind']=='CONDITION_APPLIES' and r['association_status']=='SUPPORTED']
        self.assertTrue(supported)
        self.assertTrue(all(r['signal']['scope']=='ROW' for r in supported))

    def test_duplicate_and_overlapping_observations_preserve_ids(self):
        obs = inputs(tokens=[token('a','Depth 12 in'),token('b','Depth 12 in')])
        cs = discover(obs)
        self.assertEqual(len({c['observation_ids'][0] for c in cs}), 2)
        self.assertTrue(all(c['association_status']=='UNRESOLVED' for c in cs))

    def test_deterministic_shuffled_inputs(self):
        obs=inputs(tokens=schedule())
        self.assertEqual(canonical(discover(obs)), canonical(discover(list(reversed(obs)))))

    def test_mutation_does_not_change_inputs(self):
        obs=inputs('Strength 3000 psi');before=copy.deepcopy(obs)
        discover(obs); self.assertEqual(obs,before)

    def test_tampered_observation_hash_rejected(self):
        obs=inputs('Strength 3000 psi');obs[0]['source']['document_sha256']='b'*64
        with self.assertRaises(ValueError):discover(obs)

    def test_wrong_citation_hash_rejected_even_rehashed(self):
        obs=inputs('Strength 3000 psi');o=obs[0];o['citations'][0]['document_sha256']='b'*64
        o['id']=identifier('observation-',{k:v for k,v in o.items() if k!='id'})
        with self.assertRaises(ValueError):discover(obs)

    def test_invalid_v2_fields_and_status(self):
        obs=inputs('Strength 3000 psi');cs=discover(obs)
        for field,value in [('schema_version',1),('comparison_ready',True),('evidence_status','FOUND'),('made_up',1)]:
            c=copy.deepcopy(cs[0]);c[field]=value
            with self.assertRaises(ValueError):validate_record(c,{o['id']:o for o in obs})

    def test_fabricated_observation_reference(self):
        obs=inputs('Strength 3000 psi');c=discover(obs)[0];c['observation_ids']=['invented']
        c['id']=identifier('semantic-',{k:v for k,v in c.items() if k!='id'})
        with self.assertRaises(ValueError):validate_record(c,{o['id']:o for o in obs})

    def test_wrong_citation_page_rejected_even_rehashed(self):
        obs=inputs('Depth 12 in');o=obs[0];o['citations'][0]['page_number']=2
        o['id']=identifier('observation-',{k:v for k,v in o.items() if k!='id'})
        with self.assertRaises(ValueError):discover(obs)

    def test_empty_normalization_schema_rejected(self):
        obs=inputs('Depth 12 in');c=discover(obs)[0];c['normalized_value']={}
        c['id']=identifier('semantic-',{k:v for k,v in c.items() if k!='id'})
        with self.assertRaises(ValueError):validate_record(c,{o['id']:o for o in obs})

    def test_unit_alias_tampering_rejected(self):
        obs=inputs('Strength 3000 psi');c=discover(obs)[0];c['unit']['normalized']='psf'
        c['id']=identifier('semantic-',{k:v for k,v in c.items() if k!='id'})
        with self.assertRaises(ValueError):validate_record(c,{o['id']:o for o in obs})

    def test_nonfinite_rotated_source_geometry(self):
        for x in (float('nan'), float('inf'), -1, 700):
            with self.assertRaises(ValueError):
                observation('Depth 12 in',SOURCE,[[x,10],[100,10],[100,20],[10,20]],
                    method='NATIVE_TEXT',citations=[],upstream_id='x',state='OBSERVED',provenance={})

    def test_budget_limits_fail_explicitly(self):
        obs=inputs('Depth 12 in; Width 24 in')
        with self.assertRaises(ValueError):discover(obs,DiscoveryConfig(max_candidates=1))
        with self.assertRaises(ValueError):discover(obs,DiscoveryConfig(max_text_chars=1))
        with self.assertRaises(ValueError):link(discover(obs),obs,DiscoveryConfig(max_relationships=1))

    def test_explicit_detail_and_sheet_targets_required(self):
        obs=inputs('Depth 12 in, see Detail 2 / S-101')
        target=observation('Detail 2 / S-101',SOURCE,[[10,100],[100,100],[100,110],[10,110]],
            method='NATIVE_TEXT',citations=[],upstream_id='detail',state='OBSERVED',provenance={})
        sheet=observation('SHEET S-101',SOURCE,[[10,120],[100,120],[100,130],[10,130]],
            method='NATIVE_TEXT',citations=[],upstream_id='sheet',state='OBSERVED',provenance={})
        rs=link(discover(obs),obs+[target,sheet])
        self.assertTrue(any(r['kind']=='CALLOUT_TO_DETAIL' and r['association_status']=='SUPPORTED' for r in rs))
        self.assertTrue(any(r['kind']=='DETAIL_TO_SHEET' and r['association_status']=='SUPPORTED' for r in rs))

    def test_missing_or_duplicate_detail_target_not_selected(self):
        obs=inputs('Depth 12 in, see Detail 2 / S-101');cs=discover(obs)
        self.assertTrue(any(r['kind']=='CALLOUT_TO_DETAIL' and r['association_status']=='UNRESOLVED' for r in link(cs,obs)))
        targets=[observation('Detail 2 / S-101',SOURCE,[[10,y],[100,y],[100,y+10],[10,y+10]],method='NATIVE_TEXT',
            citations=[],upstream_id=str(y),state='OBSERVED',provenance={}) for y in (100,120)]
        self.assertTrue(any(r['kind']=='CALLOUT_TO_DETAIL' and r['association_status']=='COMPETING' for r in link(cs,obs+targets)))

    def test_cross_document_detail_not_used(self):
        obs=inputs('Depth 12 in, see Detail 2 / S-101')
        other=observation('Detail 2 / S-101',{**SOURCE,'document_sha256':'b'*64},[[10,100],[100,100],[100,110],[10,110]],
            method='NATIVE_TEXT',citations=[],upstream_id='detail',state='OBSERVED',provenance={})
        rs=link(discover(obs),obs+[other])
        self.assertFalse(any(r['kind']=='CALLOUT_TO_DETAIL' and r['association_status']=='SUPPORTED' for r in rs))


class SemanticExportTests(unittest.TestCase):
    setUp = context_fixtures.ContextExportTests.setUp
    fixture = context_fixtures.ContextExportTests.fixture

    def export(self, name='semantic', **kwargs):
        return emit_discovery(self.root/name,input_dir=self.root/'run',workspace=self.root,**kwargs)

    def records(self,name='semantic'):
        return [json.loads(l) for l in (self.root/name/FILES[0]).read_text().splitlines()]

    def test_native_export_no_cloud_and_v1_unchanged(self):
        self.fixture();before={p:sha256(p) for p in (self.root/'run').rglob('*') if p.is_file()}
        with patch('socket.socket.connect',side_effect=AssertionError('network')):
            self.export();validate_discovery(self.root/'semantic',workspace=self.root)
        self.assertEqual(before,{p:sha256(p) for p in before})
        self.assertTrue(self.records())
        self.assertTrue(all(c['evidence_status']=='REVIEW_REQUIRED' for c in self.records()))
        self.assertFalse((self.root/'semantic/confirmed_evidence.jsonl').exists())

    def test_all_four_page_rotations(self):
        for rotation in (0,90,180,270):
            other=SemanticExportTests();other.setUp();self.addCleanup(other.doCleanups)
            other.fixture(rotation);other.export();validate_discovery(other.root/'semantic',workspace=other.root)
            self.assertTrue(all(c['source']['page_rotation_degrees']==rotation for c in other.records()))

    def test_reproducible_and_resumed_output_bytes(self):
        self.fixture();self.export('first');self.export('second',resume_from=self.root/'first')
        for name in FILES:self.assertEqual((self.root/'first'/name).read_bytes(),(self.root/'second'/name).read_bytes())

    def test_interrupted_page_checkpoint_resumes(self):
        self.fixture(pages=2)
        from src.structural import run_discovery as runner
        original=runner.discover;calls=[]
        def interrupt(obs,config):
            calls.append(1)
            if len(calls)==2:raise KeyboardInterrupt()
            return original(obs,config)
        with patch.object(runner,'discover',side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):self.export('interrupted')
        self.assertTrue(list((self.root/'interrupted/checkpoints').glob('*.json')))
        self.export('resumed',resume_from=self.root/'interrupted');self.export('complete')
        self.assertEqual((self.root/'resumed'/FILES[0]).read_bytes(),(self.root/'complete'/FILES[0]).read_bytes())

    def test_rehashed_forged_v2_output_rejected(self):
        self.fixture();self.export();p=self.root/'semantic';records=self.records()
        records[0]['normalized_value']={'kind':'SCALAR','values':['999999']}
        records[0]['id']=identifier('semantic-',{k:v for k,v in records[0].items() if k!='id'})
        (p/FILES[0]).write_text(''.join(canonical(r)+'\n' for r in records))
        self.rehash(p)
        with self.assertRaises(ValueError):validate_discovery(p,workspace=self.root)

    def rehash(self,p):
        summary=json.loads((p/FILES[4]).read_text());summary['outputs_sha256'][FILES[0]]=sha256(p/FILES[0])
        summary.pop('summary_sha256');summary['summary_sha256']=hashlib.sha256(canonical(summary).encode()).hexdigest()
        (p/FILES[4]).write_text(canonical(summary)+'\n')

    def test_missing_artifact_rejected(self):
        self.fixture();self.export();(self.root/'semantic'/FILES[1]).unlink()
        with self.assertRaises(OSError):validate_discovery(self.root/'semantic',workspace=self.root)

    def test_source_pdf_tampering_rejected(self):
        self.fixture();self.export();self.pdf.write_bytes(self.pdf.read_bytes()+b'changed')
        with self.assertRaises(ValueError):validate_discovery(self.root/'semantic',workspace=self.root)

    def test_changed_config_checkpoint_incompatible(self):
        self.fixture();self.export('first')
        with self.assertRaises(CheckpointError):self.export('resumed',resume_from=self.root/'first',config=DiscoveryConfig(max_candidates=12))

    def test_corrupted_progress_checkpoint_rejected(self):
        self.fixture();self.export('first')
        for p in (self.root/'first/checkpoints').glob('*.json'):
            payload=json.loads(p.read_text())
            if payload['body']['key']=='semantic-progress':p.write_text('{}');break
        with self.assertRaises(CheckpointError):self.export('resumed',resume_from=self.root/'first')

    def test_no_overwrite_or_source_destination(self):
        self.fixture();self.export()
        with self.assertRaises(FileExistsError):self.export()
        with self.assertRaises(ValueError):emit_discovery(self.root,input_dir=self.root/'run',workspace=self.root)

    def test_v1_conversion_preserves_status_and_missing_fields(self):
        self.fixture();self.export(config=DiscoveryConfig(convert_v1=True))
        rows=[json.loads(l) for l in (self.root/'semantic'/FILES[2]).read_text().splitlines()]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r['evidence_status'],r['provenance']['original_record']['status'])
            self.assertIsNone(r['subject']);self.assertIsNone(r['conditions']);self.assertFalse(r['comparison_ready'])
        validate_discovery(self.root/'semantic',workspace=self.root)

    def test_legacy_conversion_tampered_value_rejected(self):
        from tests.evidence.test_evidence import fixture
        from src.evidence.extract_evidence import extract_candidate
        candidate,ts=fixture('Footings shall be embedded at least 12 inches below grade.','footing_embedment',role='structural')
        record=next(r for r in extract_candidate(candidate,ts) if r['status']=='FOUND')
        converted=convert_v1(record,ts)
        self.assertEqual(converted['evidence_status'],'FOUND')
        self.assertEqual(converted['normalized_value'],'12')
        record['value']='999999'
        with self.assertRaises(ValueError):convert_v1(record,ts)

    def test_pipeline_opt_in_canonical_bytes_unchanged(self):
        self.fixture();before={str(p.relative_to(self.root/'run')):p.read_bytes() for p in (self.root/'run').rglob('*') if p.is_file() and 'checkpoints' not in p.parts}
        run_structural(self.pdf,self.root/'optin',project_id='artificial',workspace=self.root,secondary='none',semantic_discovery=True)
        # Input-directory/output-path fields differ between fresh runs; compare canonical evidence records,
        # immutable tokens and returned v1 extraction schema, not directory-sensitive summary hashes.
        for name in ('ocr_tokens.jsonl','normalized_evidence/normalized_evidence.jsonl','normalized_evidence/confirmed_evidence.jsonl','normalized_evidence/evidence_proposals.jsonl'):
            self.assertEqual(before[name],(self.root/'optin'/name).read_bytes())
        self.assertTrue((self.root/'optin/semantic'/FILES[4]).is_file())


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class SampleSemanticTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'benchmarks/ocr').mkdir(parents=True)
        (self.root/'benchmarks/ocr/benchmark_manifest.csv').write_text('document_sha256,split\n')
        self.pdf=self.root/'sample.pdf'
        doc=fitz.open();p=doc.new_page(width=200,height=120);p.insert_text((20,30),'Novel factor: 4.5%')
        doc.save(self.pdf);doc.close()
        from src.structural.visual.samples import register
        register(self.pdf,self.root/'registered',workspace=self.root,project_id='synthetic',page=1,
            bbox=[5,5,180,90],padding=0,task='NOTE',reason='Synthetic source',local_source_approved=True)

    def test_native_only_sample_without_ocr_or_cloud(self):
        with patch('socket.socket.connect',side_effect=AssertionError('network')),patch(
            'src.structural.visual.authorization.load_key',side_effect=AssertionError('credentials')):
            emit_discovery(self.root/'semantic',sample=self.root/'registered/sample.json',workspace=self.root)
            validate_discovery(self.root/'semantic',workspace=self.root)
        cs=read_lines(self.root/'semantic'/FILES[0]);self.assertEqual(cs[0]['raw_value'],'4.5%')
        self.assertTrue(cs[0]['citations'][0]['token_id'].startswith('ocr-'))
        self.assertEqual(cs[0]['provenance']['reader_provenance']['readers'][0]['source'],'NATIVE_PDF_TEXT')

    def visual(self):
        from src.structural.visual.samples import run_sample
        from src.structural.visual.contracts import Mode
        from src.structural.visual.providers import MockProvider
        from tests.structural.test_visual_provider import observation as mock_observation
        raw=canonical({'observations':[mock_observation(text='4.5%',quantity='4.5',unit='%')]})
        run_sample(self.root/'registered/sample.json',self.root/'visual',workspace=self.root,mode=Mode.MOCK,provider=MockProvider((raw,)))

    def test_saved_visual_proposals_stay_review_required(self):
        self.visual()
        with patch('socket.socket.connect',side_effect=AssertionError('network')):
            emit_discovery(self.root/'semantic',sample=self.root/'registered/sample.json',visual_output=self.root/'visual',workspace=self.root)
            validate_discovery(self.root/'semantic',workspace=self.root)
        cs=read_lines(self.root/'semantic'/FILES[0]);visual=[c for c in cs if c['provenance']['method']=='GEMINI_PROPOSAL']
        self.assertEqual(len(visual),1);self.assertEqual(visual[0]['evidence_status'],'REVIEW_REQUIRED')
        self.assertTrue(visual[0]['provenance']['crop']['crop_sha256'])
        self.assertFalse((self.root/'semantic/confirmed_evidence.jsonl').exists())

    def test_corrupted_saved_visual_proposal_rejected(self):
        self.visual();path=self.root/'visual/visual_proposals.jsonl';path.write_text('{}\n')
        with self.assertRaises(ValueError):emit_discovery(self.root/'semantic',sample=self.root/'registered/sample.json',visual_output=self.root/'visual',workspace=self.root)

    def test_fake_visual_source_hash_rejected(self):
        self.visual()
        ps=read_lines(self.root/'visual/visual_proposals.jsonl');rs=read_lines(self.root/'visual/visual_requests.jsonl')
        ps[0]['source']['document_sha256']='b'*64
        with self.assertRaises(ValueError):from_visual(ps[0],rs[0]['request'])

    def test_sample_missing_crop_rejected(self):
        next((self.root/'registered/crop_cache').glob('*.png')).unlink()
        with self.assertRaises((ValueError,OSError)):emit_discovery(self.root/'semantic',sample=self.root/'registered/sample.json',workspace=self.root)

    def test_partial_source_block_is_omitted_explicitly(self):
        from src.structural.visual.samples import register
        register(self.pdf,self.root/'partial',workspace=self.root,project_id='synthetic',page=1,
            bbox=[20,20,30,30],padding=0,task='NOTE',reason='Deliberate partial source',local_source_approved=True)
        emit_discovery(self.root/'semantic',sample=self.root/'partial/sample.json',workspace=self.root)
        d=json.loads((self.root/'semantic'/FILES[3]).read_text())
        self.assertEqual(d['candidate_count'],0)
        self.assertTrue(d['pages'][0]['omitted_partial_native_token_ids'])


def read_lines(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines()]
