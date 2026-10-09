"""Controlled cell associations; no synthetic answers in project benchmarks."""
import copy
import unittest
from src.evidence.tables import table_records
from src.evidence.grounding import verify_claim
from src.evidence.schema import validate_record
from tests.evidence.test_evidence import fixture


def cell(identifier, text, row, col, **updates):
    _, tokens = fixture(text, 'table')
    t = tokens['t1']
    t.update(token_id=identifier, table_id='table-controlled', table_row_index=row,
             table_column_index=col, table_row_span=1, table_column_span=1,
             bbox_pdf=[col*100,row*20,col*100+90,row*20+15])
    t.update(updates)
    return t


class TableHardeningTests(unittest.TestCase):
    def test_merged_increment_context_cannot_be_silently_dropped(self):
        tokens = {t['token_id']: t for t in (
            cell('title', 'ALLOW SOIL BEARING PRESSURES (PSF)', 0, 0, table_column_span=4),
            cell('h', 'MAXIMUM ALLOW (PSF)', 1, 3),
            cell('increment', 'INCREASE PER ADDITIONAL FT DEPTH - WIDTH', 1, 1,
                 table_column_span=2, review_action='REVIEW'),
            cell('l', 'FOOTING', 2, 0), cell('v', '5000', 2, 3))}
        self.assertEqual(table_records(tokens), [])
        tokens['increment']['review_action'] = 'NATIVE_NOT_SCORED'
        record = table_records(tokens)[0]
        self.assertIn('increment', record['source_token_ids'])
        self.assertIn('INCREASE PER ADDITIONAL', record['source_context'])
        self.assertTrue(verify_claim(record, record['source_context'], tokens))

    def test_split_header_unit_is_cited_without_borrowing_columns(self):
        tokens = {t['token_id']: t for t in (
            cell('h', 'MIN WIDTH', 0, 1), cell('u', '(IN)', 1, 1),
            cell('l', 'Footing', 2, 0), cell('v', '12', 2, 1))}
        record = table_records(tokens)[0]
        self.assertEqual(record['kind'], 'footing_width')
        self.assertEqual(set(record['source_token_ids']), {'h', 'u', 'l', 'v'})
        self.assertTrue(verify_claim(record, record['source_context'], tokens))
        tokens['u']['review_action'] = 'REVIEW'
        self.assertEqual(table_records(tokens), [])
        tokens['u']['review_action'] = 'NATIVE_NOT_SCORED'
        tokens['u']['table_column_index'] = 2
        self.assertEqual(table_records(tokens), [])

    def table(self, header="Concrete compressive strength (psi)", label='Footing'):
        return {t['token_id']:t for t in (cell('h', header, 0, 1), cell('l', label, 1, 0), cell('v', '3000', 1, 1))}

    def test_explicit_header_row_value_are_all_cited_and_rebuilt(self):
        tokens = self.table()
        records = table_records(tokens)
        self.assertEqual(len(records), 1)
        r = records[0]
        self.assertEqual((r['kind'],r['value'],r['unit']), ('concrete_strength','3000','psi'))
        self.assertEqual(set(r['source_token_ids']), {'h','l','v'})
        self.assertFalse(r['comparison_ready'])
        validate_record(r)
        self.assertTrue(verify_claim(r, r['source_context'], tokens))
        altered = copy.deepcopy(r)
        altered['citations'][0]['table_column_index'] = 0
        self.assertFalse(verify_claim(altered, altered['source_context'], tokens))

    def test_ambiguous_or_unchecked_cells_never_promote(self):
        for header in ("Concrete strength (psi/ksi)", 'Concrete strength 3.0 KSI', 'Age (days)', 'Concrete strength'):
            self.assertEqual(table_records(self.table(header)), [], header)
        for update in ({'review_action':'REVIEW'}, {'table_row_span':2}, {'text':'3000-4000'},
                       {'table_column_index':2}, {'table_row_span':None}):
            tokens = self.table()
            tokens['v'].update(update)
            self.assertEqual(table_records(tokens), [], update)
        tokens = self.table()
        tokens['h']['review_action'] = 'REVIEW'
        self.assertEqual(table_records(tokens), [])
        self.assertEqual(table_records(self.table(label='#4')), [])

    def test_footing_units_and_bearing_full_span_title_required(self):
        for header, kind in [('MIN DEPT (IN)','footing_embedment'), ('MIN WIDTH (IN)','footing_width')]:
            tokens = self.table(header)
            tokens['v']['text'] = '12'
            r = table_records(tokens)[0]
            self.assertEqual((r['kind'],r['value'],r['unit']), (kind,'12','in'))
            validate_record(r)
        tokens = self.table('BASIC ALLOW (PSF)')
        self.assertEqual(table_records(tokens), [])
        tokens['title'] = cell('title', 'ALLOW SOIL BEARING PRESSURES (PSF)', 0, 0, table_column_span=2)
        tokens['h']['table_row_index'] = 1
        tokens['l']['table_row_index'] = tokens['v']['table_row_index'] = 2
        r = table_records(tokens)[0]
        self.assertEqual((r['kind'],r['value'],r['unit']), ('bearing_pressure','3000','psf'))
        validate_record(r)
        self.assertTrue(verify_claim(r,r['source_context'],tokens))
        tokens['title']['review_action'] = 'REVIEW'
        self.assertEqual(table_records(tokens), [])

    def test_two_column_parameter_label_needs_explicit_subject_and_unit(self):
        tokens = {t['token_id']:t for t in (
            cell('label', 'Foundation Depth (inches below adjacent grade)', 0, 0),
            cell('value', '12', 0, 1))}
        r = table_records(tokens)[0]
        self.assertEqual((r['kind'],r['value'],r['unit']), ('footing_embedment','12','in'))
        self.assertEqual(set(r['source_token_ids']), {'label','value'})
        self.assertTrue(verify_claim(r,r['source_context'],tokens))
        tokens['label']['text'] = 'Pavement depth (inches)'
        self.assertEqual(table_records(tokens), [])
