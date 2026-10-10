"""Source-grounded context positives and deliberately unsupported associations."""
import copy
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz

from src.pipeline.run_structural import run_structural
from src.structural.context_assembly import assemble_page
from src.structural.context_schema import AssemblyConfig, canonical
from src.structural.run_context import FILES, emit_context, validate_context
from src.structural.run_diagnostics import prepare_run
from src.structural.router import RoutingPolicy
from src.ocr.checkpoints import CheckpointError
from tests.structural.test_region_routing import backend


def token(identifier, text, x=10, y=10, *, region='region-notes', table=None, row=0, column=0,
          row_span=1, column_span=1, action='KEEP_PRIMARY', line=None, width=120):
    return {'token_id':identifier, 'text':text,
        'project_id':'artificial', 'role':'structural', 'document_id':'document-artificial',
        'document_name':'synthetic.pdf', 'document_sha256':'a'*64, 'source_path':'synthetic.pdf',
        'page_number':1, 'coordinate_frame':'ROTATED_PAGE_POINTS',
        'polygon_pdf':[[x,y],[x+width,y],[x+width,y+10],[x,y+10]],
        'confidence':.99, 'engine':'paddleocr', 'engine_version':'test-double',
        'model_name':'synthetic-reader', 'model_version':'1', 'source':'OCR',
        'review_action':action, 'hypothesis_role':'PRIMARY', 'line_id':line or identifier,
        'region_id':region, 'region_type':'TABLE_OR_SCHEDULE' if table else 'GENERAL_NOTES',
        'table_id':table, 'table_row_index':row if table else None,
        'table_column_index':column if table else None, 'table_row_span':row_span if table else None,
        'table_column_span':column_span if table else None}


def cell(identifier, text, row, column, *, table='table-one', column_span=1, row_span=1, action='KEEP_PRIMARY'):
    return token(identifier,text,x=10+column*140,y=10+row*20,region='region-'+table,
        table=table,row=row,column=column,row_span=row_span,column_span=column_span,action=action)


def schedule(multilevel=False, unit=True):
    offset = int(multilevel)
    tokens = [cell('id-header','Footing ID',offset,0),
        cell('depth-header','Minimum depth'+(' (in)' if unit else ''),offset,1),
        cell('width-header','Width (in)',offset,2),
        cell('f1','F1',offset+1,0),cell('depth','12',offset+1,1),cell('width','24',offset+1,2)]
    if multilevel:
        tokens.extend([cell('dimensions','Dimensions',0,1,column_span=2),
                       cell('id-parent','Footing',0,0)])
    return tokens


def select(records, kind, state=None):
    return [r for r in records if r['kind']==kind and (state is None or r['state']==state)]


class AssemblyTests(unittest.TestCase):
    def test_numbered_continuation_negation_exception_and_condition(self):
        tokens=[token('one','1. Footings shall not be placed at a depth of'),
                token('two','less than 12 inches, unless otherwise noted.',y=25)]
        records=assemble_page(tokens)
        self.assertEqual(len(select(records,'NOTE_BLOCK')),1)
        block=select(records,'NOTE_BLOCK')[0]
        self.assertIn('shall not',block['data']['text'])
        self.assertIn('\nless than',block['data']['text'])
        self.assertIn('unless',block['data']['qualifications'])
        self.assertEqual(len(select(records,'CONTINUES','SUPPORTED')),1)
        self.assertTrue(select(records,'CONDITION_APPLIES','SUPPORTED'))

    def test_new_number_and_bullet_break_continuation(self):
        for start in ('2. ','• ','- '):
            records=assemble_page([token('a','1. Concrete shall be'),token('b',start+'steel grade 60.',y=25)])
            self.assertEqual(len(select(records,'NOTE_BLOCK')),2)
            self.assertFalse(select(records,'CONTINUES','SUPPORTED'))

    def test_adjacent_unrelated_annotations_do_not_join(self):
        records=assemble_page([token('a','Concrete grade 40'),token('b','waterproofing required',y=25)])
        self.assertEqual(len(select(records,'NOTE_BLOCK')),2)

    def test_unfinished_phrase_cannot_attach_unrelated_annotation(self):
        records=assemble_page([token('a','Minimum footing depth of'),token('b','waterproofing required',y=25)])
        self.assertFalse(select(records,'CONTINUES','SUPPORTED'))
        self.assertTrue(select(records,'CONTINUES','UNRESOLVED'))

    def test_missing_table_topology_is_explicit(self):
        t=token('a','Footing schedule 12 inches',action='REVIEW')
        t['region_type']='TABLE_OR_SCHEDULE'
        self.assertTrue(select(assemble_page([t]),'HEADER_TO_CELL','UNRESOLVED'))

    def test_terminal_sentence_does_not_join(self):
        records=assemble_page([token('a','Concrete shall be 3000 psi.'),token('b','unless supported by a separate note.',y=25)])
        self.assertEqual(len(select(records,'NOTE_BLOCK')),2)

    def test_shuffled_ocr_order_is_visual_and_deterministic(self):
        tokens=[token('a','1. Footings shall be placed at depth of'),token('b','12 inches.',y=25)]
        self.assertEqual(canonical(assemble_page(tokens)),canonical(assemble_page(list(reversed(tokens)))))

    def test_table_and_footnote_order_is_deterministic(self):
        tokens=schedule(multilevel=True)
        tokens[3]['text']='F1*'
        tokens.append(cell('note','* Minimum applies only if specified.',3,0,column_span=3))
        self.assertEqual(canonical(assemble_page(tokens)),canonical(assemble_page(list(reversed(tokens)))))

    def test_same_line_tokens_geometry_and_original_ids(self):
        tokens=[token('a','Minimum',width=50,line='line-shared'),
                token('b','depth 12 inches.',x=64,width=100,line='line-shared')]
        records=assemble_page(tokens)
        self.assertEqual(select(records,'LINE')[0]['data']['text'],'Minimum depth 12 inches.')
        self.assertEqual([c['token_id'] for c in select(records,'LINE')[0]['citations']],['a','b'])

    def test_shared_line_id_cannot_bridge_distant_columns(self):
        records=assemble_page([token('a','Depth',line='same',width=30),token('b','12 inches',x=300,line='same')])
        self.assertEqual(len(select(records,'LINE','UNRESOLVED')),2)

    def test_split_regions_do_not_authorize_a_join(self):
        records=assemble_page([token('a','Footings shall have a depth of'),
            token('b','12 inches.',y=25,region='region-other')])
        self.assertFalse(select(records,'CONTINUES','SUPPORTED'))
        self.assertTrue(select(records,'CONTINUES','UNRESOLVED'))

    def test_model_provenance_cannot_be_cross_joined(self):
        tokens=[token('a','Footings shall be placed at a depth of'),token('b','12 inches.',y=25)]
        tokens[1]['model_version']='different'
        self.assertFalse(select(assemble_page(tokens),'CONTINUES','SUPPORTED'))

    def test_table_id_collision_across_regions_cannot_borrow_headers(self):
        tokens=schedule()
        tokens[4]['region_id']='region-unrelated'
        self.assertTrue(any(r['state']=='UNRESOLVED' and r['from_id'] in
            {c['id'] for c in select(assemble_page(tokens),'CELL') if c['data']['text']=='12'}
            for r in select(assemble_page(tokens),'HEADER_TO_CELL')))

    def test_review_and_abstain_are_never_supported_links(self):
        for action in ('REVIEW','ABSTAIN','UNCHECKED'):
            records=assemble_page([token('a','Footings shall be',action=action),token('b','12 inches.',y=25)])
            self.assertEqual(select(records,'CONTINUES')[0]['state'],'REVIEW')
            self.assertFalse(any(r['evidence_status']!='ASSEMBLED_CONTEXT_ONLY' or r['comparison_ready'] for r in records))

    def test_seam_warnings_remain_review(self):
        t=token('a','Minimum depth 12 inches.')
        t['reading_warnings']=['UNRESOLVED_TILE_SEAM']
        self.assertEqual(select(assemble_page([t]),'QUANTITY_TO_UNIT')[0]['state'],'REVIEW')

    def test_clipped_native_context_cannot_support_quantity_links(self):
        t=token('native','Minimum depth 12 inches.',action='NATIVE_NOT_SCORED')
        t.update(source='NATIVE_PDF_TEXT',confidence=None,engine='native_pdf_text',model_name=None,model_version=None)
        line={'token_id':'native','text':t['text'],'bbox_pdf':[10,10,130,20],
              'source_block_line_index':0,'clipped':True}
        records=assemble_page([t],native_lines=[line])
        self.assertFalse(select(records,'QUANTITY_TO_UNIT','SUPPORTED'))
        self.assertTrue(select(records,'QUANTITY_TO_UNIT','REVIEW'))

    def test_single_header_value_unit_and_row_identifier(self):
        records=assemble_page(schedule())
        self.assertEqual(len(select(records,'HEADER_TO_CELL','SUPPORTED')),2)
        self.assertEqual(len(select(records,'ROW_IDENTIFIER','SUPPORTED')),2)
        self.assertEqual(len(select(records,'QUANTITY_TO_UNIT','SUPPORTED')),2)
        table=select(records,'TABLE')[0]
        self.assertTrue(table['data']['topology_evidence'])
        self.assertTrue(table['data']['text_content_evidence'])

    def test_multilevel_merged_header_records_inheritance(self):
        records=assemble_page(schedule(multilevel=True))
        links=select(records,'HEADER_TO_CELL','SUPPORTED')
        self.assertEqual(len(links),2)
        self.assertTrue(all(len(r['data']['inheritance_chain'])==2 for r in links))

    def test_separate_unit_header_and_parent_unit(self):
        for parent,leaf in (('Minimum depth','(in)'),('Dimensions (in)','Minimum depth')):
            tokens=[cell('parent',parent,0,1),cell('leaf',leaf,1,1),cell('f','F1',2,0),cell('v','12',2,1)]
            records=assemble_page(tokens)
            self.assertEqual(len(select(records,'QUANTITY_TO_UNIT','SUPPORTED')),1)

    def test_missing_units_are_explicitly_unresolved(self):
        records=assemble_page(schedule(unit=False))
        self.assertEqual(len(select(records,'QUANTITY_TO_UNIT','UNRESOLVED')),1)
        self.assertEqual(len(select(records,'QUANTITY_TO_UNIT','SUPPORTED')),1)
        self.assertTrue(select(assemble_page([token('n','Minimum depth 12.')]),'QUANTITY_TO_UNIT','UNRESOLVED'))

    def test_exact_source_value_and_unit_no_conversion(self):
        records=assemble_page([token('q','Maximum pressure 3,000 kPa.')])
        q=select(records,'QUANTITY')[0]
        self.assertEqual(q['data']['raw_value'],'3,000')
        self.assertEqual(q['data']['normalized_value'],'3000')
        self.assertEqual(select(records,'UNIT')[0]['data']['normalized_unit'],'kPa')
        self.assertEqual(q['citations'][0]['raw_token_text'],'Maximum pressure 3,000 kPa.')

    def test_compound_ranges_fractions_and_units_do_not_become_scalars(self):
        for text in ('Width 12-24 inches.', 'Width 1/2 inches.', 'Width 3\'-6".', 'Width 12 in/ft.'):
            records=assemble_page([token('q',text)])
            self.assertTrue(select(records,'QUANTITY','UNRESOLVED'),text)
            self.assertTrue(all(q['data']['normalized_value'] is None for q in select(records,'QUANTITY')),text)
            self.assertFalse(select(records,'QUANTITY_TO_UNIT','SUPPORTED'),text)

    def test_qualifier_wording_is_not_globally_assigned_to_every_quantity(self):
        records=assemble_page([token('q','Maximum pressure 3,000 psi; minimum pressure 2,000 psi.')])
        quantities=select(records,'QUANTITY')
        self.assertEqual(len(quantities),2)
        self.assertTrue(all(q['data']['qualifier_observations'] and all(
            observed['association_state']=='UNRESOLVED' for observed in q['data']['qualifier_observations']) for q in quantities))

    def test_wrong_column_units_never_borrowed(self):
        tokens=[cell('h','Depth',0,1),cell('wrong','Width (in)',0,2),cell('f','F1',1,0),cell('v','12',1,1)]
        self.assertTrue(select(assemble_page(tokens),'QUANTITY_TO_UNIT','UNRESOLVED'))

    def test_adjacent_schedules_do_not_share_headers(self):
        tokens=schedule()+[cell('other-f','F2',1,0,table='table-two'),cell('other-v','12',1,1,table='table-two')]
        records=assemble_page(tokens)
        links=[r for r in select(records,'HEADER_TO_CELL') if r['source']['page_number']==1]
        self.assertEqual(len([r for r in links if r['state']=='UNRESOLVED']),1)

    def test_header_below_value_is_not_supported(self):
        tokens=[cell('f','F1',0,0),cell('v','12',0,1),cell('h','Depth (in)',1,1)]
        self.assertFalse(select(assemble_page(tokens),'HEADER_TO_CELL','SUPPORTED'))

    def test_discontinuous_header_rows_are_unresolved(self):
        tokens=[cell('h','Depth (in)',0,1),cell('f','F1',2,0),cell('v','12',2,1)]
        self.assertFalse(select(assemble_page(tokens),'HEADER_TO_CELL','SUPPORTED'))

    def test_conflicting_and_duplicate_values_never_chosen(self):
        for value in ('12 / 24','12 12'):
            tokens=schedule()
            tokens[4]['text']=value
            records=assemble_page(tokens)
            self.assertTrue(select(records,'HEADER_TO_CELL','COMPETING'))
            self.assertFalse(any(r['kind']=='QUANTITY' and r['citations'][0]['token_id']=='depth' for r in records))

    def test_overlapping_merged_cells_are_competing(self):
        tokens=schedule()+[cell('competing','24',1,1,column_span=2)]
        self.assertTrue(select(assemble_page(tokens),'HEADER_TO_CELL','COMPETING'))

    def test_row_specific_footnote_does_not_become_table_wide(self):
        tokens=schedule()
        tokens[3]['text']='F1*'
        tokens.append(cell('note','* Minimum depth applies only if grade 60 is used.',2,0,column_span=3))
        records=assemble_page(tokens)
        supported=select(records,'FOOTNOTE_APPLIES','SUPPORTED')
        self.assertEqual(len(supported),1)
        self.assertEqual(supported[0]['data']['scope'],'ROW')
        self.assertEqual(select(records,'CONDITION_APPLIES','SUPPORTED')[-1]['data']['scope'],'ROW')

    def test_table_title_marker_explicit_scope(self):
        tokens=[cell('title','FOOTING SCHEDULE*',0,0,column_span=3)]
        for t in schedule():
            t['table_row_index']+=1
            t['polygon_pdf']=[[x,y+20] for x,y in t['polygon_pdf']]
            tokens.append(t)
        tokens.append(cell('note','* Maximum values apply only if grade 60 is used.',3,0,column_span=3))
        records=assemble_page(tokens)
        link=select(records,'FOOTNOTE_APPLIES','SUPPORTED')[0]
        self.assertEqual(link['data']['scope'],'TABLE')
        self.assertFalse(link['data']['global_propagation'])

    def test_cell_specific_footnote(self):
        tokens=schedule()
        tokens[4]['text']='12†'
        tokens.append(cell('note','† Minimum applies only if specified.',2,0,column_span=3))
        links=select(assemble_page(tokens),'FOOTNOTE_APPLIES','SUPPORTED')
        self.assertEqual(len(links),1)
        self.assertEqual(links[0]['data']['scope'],'CELL')

    def test_header_marker_cannot_be_misclassified_as_a_row_condition(self):
        tokens=schedule()
        tokens[0]['text']='Footing ID*'
        tokens.append(cell('note','* Minimum applies only if specified.',2,0,column_span=3))
        records=assemble_page(tokens)
        self.assertFalse(select(records,'FOOTNOTE_APPLIES','SUPPORTED'))
        self.assertTrue(any('FOOTNOTE_SCOPE_UNRESOLVED' in r['reason_codes'] for r in records))

    def test_unreferenced_or_incomplete_footnotes_abstain(self):
        tokens=schedule()+[cell('note','* Minimum applies only if specified.',2,0,column_span=3)]
        self.assertFalse(select(assemble_page(tokens),'FOOTNOTE_APPLIES','SUPPORTED'))
        tokens[3]['text']='F1*'
        tokens[-1]['text']='* Minimum applies only if'
        self.assertFalse(select(assemble_page(tokens),'FOOTNOTE_APPLIES','SUPPORTED'))

    def test_ambiguous_duplicate_markers_require_abstention(self):
        tokens=schedule()
        tokens[3]['text']='F1*'
        tokens.extend([cell('n1','* Minimum depth applies only if grade 60.',2,0,column_span=3),
                       cell('n2','* Minimum depth applies only if grade 40.',3,0,column_span=3)])
        self.assertTrue(select(assemble_page(tokens),'FOOTNOTE_APPLIES','COMPETING'))
        self.assertFalse(select(assemble_page(tokens),'FOOTNOTE_APPLIES','SUPPORTED'))

    def test_numbered_reference_matches_only_explicit_note(self):
        tokens=schedule()+[cell('reference','F2 Note 1',2,0),
            cell('note','1. Minimum depth applies only if specified.',3,0,column_span=3)]
        self.assertTrue(select(assemble_page(tokens),'FOOTNOTE_APPLIES','SUPPORTED'))

    def test_no_unit_suffix_false_match(self):
        tokens=schedule(unit=False)
        tokens[1]['text']='Minimum strain'
        self.assertFalse(select(assemble_page(tokens),'UNIT') and any(
            u['citations'][0]['token_id']=='depth-header' for u in select(assemble_page(tokens),'UNIT')))

    def test_provenance_complete_and_inputs_immutable(self):
        tokens=schedule(multilevel=True)
        before=copy.deepcopy(tokens)
        records=assemble_page(tokens)
        self.assertEqual(tokens,before)
        ids={r['id'] for r in records}
        for r in records:
            self.assertTrue(r['citations'])
            for c in r['citations']:
                for key in ('token_id','document_sha256','polygon_pdf','engine_version','model_version','coordinate_frame','review_action'):
                    self.assertIn(key,c)
            if r['record_type']=='RELATIONSHIP':
                self.assertIn(r['from_id'],ids)
                self.assertTrue(set(r['target_ids'])<=ids)

    def test_limits_empty_and_invalid_inputs(self):
        self.assertEqual(assemble_page([]),[])
        with self.assertRaises(ValueError):
            AssemblyConfig(max_note_lines=0)
        with self.assertRaises(ValueError):
            assemble_page(schedule(),config=AssemblyConfig(max_tokens_per_page=1))
        self.assertTrue(select(assemble_page(schedule(),config=AssemblyConfig(max_table_cells=1)),'CONTAINS','UNRESOLVED'))
        with self.assertRaises(ValueError):
            assemble_page([token('a','Text'),token('a','Text')])
        bad=token('a','Text'); bad['coordinate_frame']='UNROTATED'
        with self.assertRaises(ValueError):
            assemble_page([bad])

    def test_native_note_limit_is_visible_without_an_ocr_pending_phrase(self):
        t=token('native','Footing shall be constructed using continuous reinforcement.',action='NATIVE_NOT_SCORED')
        t.update(source='NATIVE_PDF_TEXT',confidence=None,engine='native_pdf_text',model_name=None,model_version=None)
        lines=[{'token_id':'native','text':text,'bbox_pdf':[10,10+index*15,130,20+index*15],
                'source_block_line_index':index,'clipped':False}
               for index,text in enumerate(('Footing shall be constructed using','continuous reinforcement.'))]
        records=assemble_page([t],native_lines=lines,config=AssemblyConfig(max_note_lines=1))
        self.assertTrue(any('NOTE_LINE_LIMIT' in r['reason_codes'] for r in records))


class ContextExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'benchmarks/ocr').mkdir(parents=True)
        (self.root/'benchmarks/ocr/benchmark_manifest.csv').write_text('document_sha256,split\n')
        self.pdf=self.root/'synthetic.pdf'

    def fixture(self, rotation=0, pages=1):
        doc=fitz.open()
        for _ in range(pages):
            page=doc.new_page(width=420,height=300)
            page.insert_text((20,30),'STRUCTURAL NOTES\n1. Concrete shall not have a strength of\nless than 3,000 psi, unless otherwise noted.\n2. Footing depth is 12 inches.',fontsize=10)
            page.set_rotation(rotation)
        doc.save(self.pdf); doc.close()
        run_structural(self.pdf,self.root/'run',project_id='artificial',workspace=self.root,secondary='none')

    def export(self, name='context', **kwargs):
        return emit_context(self.root/'run',self.root/name,workspace=self.root,**kwargs)

    def test_native_line_recovery_numbered_notes_section_and_rotations(self):
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation):
                if (self.root/'run').exists():
                    # Each rotation gets its own temporary workspace, not deletion.
                    other=ContextExportTests(); other.setUp()
                    self.addCleanup(other.doCleanups)
                else:
                    other=self
                other.fixture(rotation)
                other.export()
                records=[json.loads(l) for l in (other.root/'context'/FILES[0]).read_text().splitlines()]
                joined=[r for r in select(records,'NOTE_BLOCK') if '\n' in r['data']['text']]
                self.assertEqual(len(joined),1)
                self.assertIn('unless otherwise noted.',joined[0]['data']['text'])
                self.assertEqual(joined[0]['data']['marker'],'1.')
                self.assertTrue(select(records,'SECTION'))
                self.assertTrue(select(records,'CONTAINS','SUPPORTED'))
                validate_context(other.root/'context')

    def test_export_reproducible_and_resume_bytes_identical(self):
        self.fixture()
        self.export('first'); self.export('second',resume_from=self.root/'first')
        for name in FILES:
            self.assertEqual((self.root/'first'/name).read_bytes(),(self.root/'second'/name).read_bytes())

    def test_interrupt_after_page_commit_preserves_durable_page(self):
        self.fixture(pages=2)
        from src.structural import run_context
        real=run_context._page
        calls=[]
        def interrupt(prepared,page,config):
            calls.append(int(page['page']))
            if int(page['page'])==2:
                raise KeyboardInterrupt()
            return real(prepared,page,config)
        with patch.object(run_context,'_page',side_effect=interrupt),self.assertRaises(KeyboardInterrupt):
            self.export('interrupted')
        journal=[json.loads(p.read_text())['body'] for p in (self.root/'interrupted/checkpoints').glob('*.json')]
        self.assertTrue(any(p['result'].get('state')=='INTERRUPTED' for p in journal))
        self.assertTrue(any(p['key']=='structural-context-page:1' for p in journal))
        self.export('resumed',resume_from=self.root/'interrupted'); self.export('complete')
        for name in FILES:
            self.assertEqual((self.root/'resumed'/name).read_bytes(),(self.root/'complete'/name).read_bytes())

    def test_source_tampering_rejected(self):
        self.fixture(); self.export()
        with self.pdf.open('ab') as f: f.write(b'changed')
        with self.assertRaises(ValueError): validate_context(self.root/'context')

    def test_missing_source_artifacts_rejected(self):
        self.fixture()
        (self.root/'run/ocr_tokens.jsonl').unlink()
        with self.assertRaises(ValueError): self.export()

    def test_corrupt_source_observations_rejected(self):
        self.fixture()
        with (self.root/'run/ocr_tokens.jsonl').open('a') as f: f.write('{}\n')
        with self.assertRaises(ValueError): self.export()

    def test_config_rules_and_model_bindings_reject_resume(self):
        self.fixture(); self.export('first')
        with self.assertRaises(CheckpointError):
            self.export('config-changed',config=AssemblyConfig(max_note_lines=2),resume_from=self.root/'first')
        with patch('src.structural.run_context.rules_binding',return_value={'rules':'changed'}),self.assertRaises(CheckpointError):
            self.export('rules-changed',resume_from=self.root/'first')
        from src.structural import run_context
        real=run_context.prepare_context
        def changed(*args,**kwargs):
            prepared=real(*args,**kwargs); prepared['policy']['model_provenance']['primary']={'model':'changed'}
            return prepared
        with patch.object(run_context,'prepare_context',side_effect=changed),self.assertRaises(CheckpointError):
            self.export('model-changed',resume_from=self.root/'first')

    def test_corrupt_checkpoint_rejected(self):
        self.fixture(); self.export('first')
        next((self.root/'first/checkpoints').glob('*.json')).write_text('broken')
        with self.assertRaises(CheckpointError): self.export('second',resume_from=self.root/'first')

    def test_rehashed_checkpoint_forgery_rejected(self):
        self.fixture(); self.export('first')
        for path in (self.root/'first/checkpoints').glob('*.json'):
            payload=json.loads(path.read_text())
            if payload['body']['key']=='structural-context-page:1':
                payload['body']['result']['records'][0]['state']='SUPPORTED'
                payload['sha256']=hashlib.sha256(json.dumps(payload['body'],sort_keys=True).encode()).hexdigest()
                path.write_text(json.dumps(payload))
        with self.assertRaises(CheckpointError): self.export('second',resume_from=self.root/'first')

    def test_missing_and_corrupt_context_outputs_rejected(self):
        self.fixture(); self.export('first'); self.export('second')
        (self.root/'first'/FILES[0]).unlink()
        with self.assertRaises(OSError): validate_context(self.root/'first')
        (self.root/'second'/FILES[0]).write_text('forged')
        with self.assertRaises(ValueError): validate_context(self.root/'second')

    def test_rehashed_relationship_forgery_rejected(self):
        self.fixture(); self.export()
        path=self.root/'context'/FILES[0]
        records=[json.loads(l) for l in path.read_text().splitlines()]
        records[0]['data']['invented']='3000 psf'
        path.write_text(''.join(canonical(r)+'\n' for r in records))
        summary_path=self.root/'context'/FILES[2]
        summary=json.loads(summary_path.read_text())
        summary['outputs_sha256'][FILES[0]]=hashlib.sha256(path.read_bytes()).hexdigest()
        summary.pop('summary_sha256')
        summary['summary_sha256']=hashlib.sha256(canonical(summary).encode()).hexdigest()
        summary_path.write_text(canonical(summary)+'\n')
        with self.assertRaises(ValueError): validate_context(self.root/'context')

    def test_opt_in_preserves_all_canonical_outputs_and_legacy_commit(self):
        self.fixture()
        files=lambda root:{str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()
            and 'context' not in p.relative_to(root).parts and not p.name.startswith('structural_diagnostic')
            and p.name not in ('structural_region_manifest.jsonl','structural_failure_trace.jsonl')}
        before=files(self.root/'run')
        self.export()
        self.assertEqual(before,files(self.root/'run'))
        code=subprocess.check_output(['git','show','13b0585:src/pipeline/run_structural.py'],text=True)
        scope={'__name__':'src.pipeline._phase2b','__package__':'src.pipeline'}
        exec(compile(code,'phase2b-baseline','exec'),scope)
        # Same input/cache/output paths are needed for summary byte comparisons.
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            out=Path(tmp)/'output'
            baseline=scope['run_structural'](self.pdf,out,project_id='artificial',workspace=self.root,secondary='none')
            expected=files(out)
            backup=out.with_name('baseline'); out.rename(backup)
            actual=run_structural(self.pdf,out,project_id='artificial',workspace=self.root,secondary='none',context_assembly=True)
            self.assertEqual(baseline,actual)
            self.assertEqual(expected,files(out))
            self.assertTrue((out/'context'/FILES[2]).is_file())
            self.assertIn('context_assembly',prepare_run(out,workspace=self.root)['coverage'])

    def test_missing_context_is_visible_in_existing_diagnostics(self):
        self.fixture()
        self.export('run/context')
        (self.root/'run/context'/FILES[0]).unlink()
        coverage=prepare_run(self.root/'run',workspace=self.root)['coverage']
        self.assertEqual(coverage['context_assembly']['status'],'INCOMPLETE')
        self.assertIn('context/'+FILES[0],coverage['missing_artifacts'])

    def test_primary_only_ocr_stays_review_and_preserves_baseline_outputs(self):
        doc=fitz.open(); page=doc.new_page(width=240,height=180)
        image=fitz.open(); ip=image.new_page(width=100,height=40)
        ip.insert_text((4,22),'Minimum depth 24 inches.',fontsize=8)
        page.insert_image(page.rect,stream=ip.get_pixmap().tobytes('png'),keep_proportion=False)
        doc.save(self.pdf); doc.close(); image.close()
        code=subprocess.check_output(['git','show','13b0585:src/pipeline/run_structural.py'],text=True)
        scope={'__name__':'src.pipeline._phase2b_ocr','__package__':'src.pipeline'}
        exec(compile(code,'phase2b-baseline','exec'),scope)
        from src.ocr.paddle_backend import PaddleOCRBackend
        from tests.structural.test_region_routing import CriticalPredictor
        out=self.root/'run'
        with patch('src.ocr.integration.PaddleOCRBackend',side_effect=lambda *args,**kwargs:PaddleOCRBackend(predictor=CriticalPredictor())):
            scope['run_structural'](self.pdf,out,project_id='artificial',workspace=self.root,secondary='none',table_backend='none')
            before={str(p.relative_to(out)):p.read_bytes() for p in out.rglob('*') if p.is_file()
                and p.name not in ('structural_region_manifest.jsonl','structural_failure_trace.jsonl','structural_diagnostics_summary.json')}
            out.rename(self.root/'previous')
            run_structural(self.pdf,out,project_id='artificial',workspace=self.root,secondary='none',table_backend='none',context_assembly=True)
        after={str(p.relative_to(out)):p.read_bytes() for p in out.rglob('*') if p.is_file()
            and 'context' not in p.relative_to(out).parts
            and p.name not in ('structural_region_manifest.jsonl','structural_failure_trace.jsonl','structural_diagnostics_summary.json')}
        self.assertEqual(before,after)
        records=[json.loads(l) for l in (out/'context'/FILES[0]).read_text().splitlines()]
        self.assertTrue(select(records,'QUANTITY_TO_UNIT','REVIEW'))
        self.assertFalse(select(records,'QUANTITY_TO_UNIT','SUPPORTED'))
        validate_context(out/'context')

    def test_missing_checked_ocr_comparisons_cannot_be_ignored(self):
        self.fixture()
        from src.structural import run_context
        real=run_context.prepare_run
        def missing(*args,**kwargs):
            result=real(*args,**kwargs)
            result['coverage']['missing_artifacts']=['ocr_stages/secondary/ocr_comparisons.jsonl']
            return result
        # The source has a disabled secondary reader; a checked-reading flag is
        # deliberately injected to test that absence cannot imply confirmation.
        original=run_context.load_run
        def checked(*args,**kwargs):
            summary,tokens,candidates,hashes=original(*args,**kwargs)
            first=next(iter(tokens.values())); first['source']='OCR'; first['review_action']='KEEP_PRIMARY'
            return summary,tokens,candidates,hashes
        with patch.object(run_context,'prepare_run',side_effect=missing),patch.object(run_context,'load_run',side_effect=checked),self.assertRaises(ValueError):
            self.export()

    def test_blank_page_explicit_zero_observation_coverage(self):
        doc=fitz.open(); doc.new_page(); doc.save(self.pdf); doc.close()
        from src.ingestion.document_pair import create_structural_input
        from src.ocr.integration import IntegratedOCRConfig,run_pair_ocr
        from src.evidence.extract_evidence import extract_run
        inp=create_structural_input(self.pdf,project_id='artificial',workspace=self.root)
        run_pair_ocr(inp,self.root/'run',workspace=self.root,cache_root=self.root/'cache',
                     config=IntegratedOCRConfig(secondary='none'),primary_factory=backend)
        extract_run(self.root/'run',self.root/'run/normalized_evidence',workspace=self.root)
        self.export()
        diagnostics=json.loads((self.root/'context'/FILES[1]).read_text())
        self.assertEqual(len(diagnostics['pages']),1)
        self.assertFalse(diagnostics['engineering_completeness_verified'])

    def test_context_cli_opt_in(self):
        from src.pipeline.run_structural import main
        with patch('src.pipeline.run_structural.run_structural',return_value={}) as mock:
            main(['--structural','synthetic.pdf','--project-id','artificial','--output','new','--context-assembly'])
        self.assertTrue(mock.call_args.kwargs['context_assembly'])

    def test_routing_independent_and_compatible(self):
        self.fixture()
        run_structural(self.pdf,self.root/'routed',project_id='artificial',workspace=self.root,
            secondary='none',routing=RoutingPolicy(),context_assembly=True)
        validate_context(self.root/'routed/context')

    def test_missing_or_corrupted_routing_dependencies_are_rejected(self):
        self.fixture()
        for name,corrupt in (('missing',False),('corrupt',True)):
            out=self.root/name
            run_structural(self.pdf,out,project_id='artificial',workspace=self.root,
                secondary='none',routing=RoutingPolicy())
            artifact=out/'ocr_stages/routing/page-1-outcome.json'
            if corrupt: artifact.write_text('{}')
            else: artifact.unlink()
            with self.assertRaises(ValueError):
                emit_context(out,self.root/(name+'-context'),workspace=self.root)

    def test_native_layout_changes_reject_resume(self):
        self.fixture(); self.export('first')
        from src.structural import run_context
        real=run_context._native_lines
        def changed(*args):
            lines=real(*args);lines[1][0]['bbox_pdf'][0]+=1
            return lines
        with patch.object(run_context,'_native_lines',side_effect=changed),self.assertRaises(CheckpointError):
            self.export('second',resume_from=self.root/'first')

    def test_missing_native_line_boundaries_are_disclosed(self):
        self.fixture()
        with patch('src.structural.run_context._native_lines',return_value=__import__('collections').defaultdict(list)):
            self.export()
        diagnostics=json.loads((self.root/'context'/FILES[1]).read_text())
        self.assertTrue(diagnostics['pages'][0]['native_line_boundaries_unavailable'])

    def test_output_source_and_symlink_guards(self):
        self.fixture()
        with self.assertRaises(ValueError):
            emit_context(self.root/'run',self.root,workspace=self.root)
        (self.root/'link').symlink_to(self.root/'run',target_is_directory=True)
        with self.assertRaises(CheckpointError):self.export('link')


if __name__=='__main__':
    unittest.main()
