import re
import unittest
from types import SimpleNamespace
from src.ocr.targeting import localized_boxes
from src.ocr.table_annotations import checked_annotation_candidates


class ReliabilityLocalizationTests(unittest.TestCase):
    def test_uncertain_locator_does_not_select_a_region(self):
        context = SimpleNamespace(page_width_points=1000, page_height_points=1000)
        self.assertEqual(localized_boxes([('bearing', [50,50,200,60], .5)], context,
                                         [re.compile('bearing')]), [])

    def test_dense_region_overflow_falls_back(self):
        context = SimpleNamespace(page_width_points=1000, page_height_points=1000)
        hits = [('bearing', [50,50,200,60], .99), ('bearing', [700,700,850,710], .99)]
        self.assertEqual(localized_boxes(hits, context, [re.compile('bearing')], max_regions=1), [])

    def test_wrapped_table_note_is_not_promoted_by_geometry(self):
        base = {'document_id':'d','page_number':1,'region_id':'r','engine':'e'}
        cell = dict(base, token_id='v', table_id='t', text='3000', bbox_pdf=[10,10,200,30])
        note = dict(base, token_id='n', table_id=None, text='* for loads including', bbox_pdf=[10,35,190,45])
        self.assertEqual(checked_annotation_candidates([cell,note]), {})
        note['text'] = '* for wind loads.'
        self.assertEqual(checked_annotation_candidates([cell,note]), {'n':'t'})
