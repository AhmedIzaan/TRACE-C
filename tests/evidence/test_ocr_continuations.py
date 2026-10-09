import unittest
from src.evidence.continuations import supported_continuation, continuation_candidates
from src.evidence.extract_evidence import collect_evidence
from src.evidence.grounding import verify_claim
from tests.evidence.test_evidence import fixture


class OCRContinuationTests(unittest.TestCase):
    def test_four_line_requirement_carries_explicit_standard(self):
        first = self.tokens()[0]
        texts = ['All fill shall be compacted to 90 percent of maximum density as determined by',
                 'ASTM D 1557 in lifts', 'as recommended in the geotechnical', "engineer's report."]
        tokens = [dict(first, token_id=f't{i}', text=text, bbox_pdf=[0,i*15,100,i*15+12],
                       polygon_pdf=[[0,i*15],[100,i*15],[100,i*15+12],[0,i*15+12]])
                  for i, text in enumerate(texts)]
        self.assertTrue(supported_continuation(tokens))
        candidates = continuation_candidates({t['token_id']:t for t in tokens})
        matching = [c for c in candidates if c['source_token_ids'][0] == 't0']
        self.assertTrue(matching)
        self.assertTrue(all(len(c['source_token_ids']) == 4 for c in matching))
        tokens[2]['review_action'] = 'REVIEW'
        self.assertFalse(supported_continuation(tokens))

    def tokens(self):
        texts = ['Footings shall extend at least', '12 inches below adjacent grade.']
        result = []
        for i, text in enumerate(texts):
            _, base = fixture(text, 'footing')
            t = base['t1']
            t.update(token_id=f't{i}', source='OCR', engine='ocr_paddleocr', confidence=.99,
                     review_action='KEEP_PRIMARY', region_id='r', region_type='GENERAL_NOTES',
                     bbox_pdf=[0, i*15, 100, i*15+12],
                     polygon_pdf=[[0,i*15],[100,i*15],[100,i*15+12],[0,i*15+12]])
            result.append(t)
        return result

    def test_checked_sentence_wrap_preserves_both_source_tokens(self):
        tokens = self.tokens()
        self.assertTrue(supported_continuation(tokens))
        mapping = {t['token_id']:t for t in tokens}
        records = collect_evidence([], mapping)
        found = [r for r in records if r['status'] == 'FOUND' and r['kind'] == 'footing_embedment']
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['value'], '12')
        self.assertEqual(len(found[0]['citations']), 2)
        self.assertTrue(verify_claim(found[0], found[0]['source_context'], mapping))

    def test_conflict_table_column_and_new_paragraph_never_join(self):
        for update in ({'review_action':'REVIEW'}, {'table_id':'table'}, {'region_id':'other'},
                       {'bbox_pdf':[200,15,300,27]}, {'bbox_pdf':[0,70,100,82]},
                       {'text':'2. 12 inches below adjacent grade.'}):
            tokens = self.tokens()
            tokens[1].update(update)
            self.assertFalse(supported_continuation(tokens), update)

    def test_complete_three_line_wrap_does_not_duplicate_two_line_version(self):
        tokens = self.tokens()
        tokens[1]['text'] = '12 inches below'
        third = dict(tokens[1], token_id='t2', text='adjacent grade.', bbox_pdf=[0,30,100,42],
                     polygon_pdf=[[0,30],[100,30],[100,42],[0,42]])
        tokens.append(third)
        mapping = {t['token_id']:t for t in tokens}
        found = [r for r in collect_evidence([],mapping) if r['status']=='FOUND' and r['kind']=='footing_embedment']
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]['source_token_ids'],['t0','t1','t2'])
        self.assertTrue(verify_claim(found[0],found[0]['source_context'],mapping))

    def test_explicit_trench_subject_survives_checked_wrap(self):
        tokens = self.tokens()
        tokens[0]['text'] = '23. Trench backfill for all storm drains in drainage easements shall be'
        tokens[1]['text'] = 'mechanically compacted to a relative density of 90%.'
        mapping = {t['token_id']:t for t in tokens}
        found = [r for r in collect_evidence([],mapping) if r['status']=='FOUND' and r['kind']=='compaction']
        self.assertEqual(len(found),1)
        self.assertEqual(found[0]['parameter'],'RELATIVE_DENSITY')
        self.assertIn('drainage easements',found[0]['source_context'])
        self.assertTrue(verify_claim(found[0],found[0]['source_context'],mapping))
