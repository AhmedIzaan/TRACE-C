"""Prepared for later execution; no model or benchmark reference answers."""
import unittest
import numpy as np
from PIL import Image
from src.ocr.preprocessing import word_variants


class QualityPreprocessingTests(unittest.TestCase):
    def test_small_text_gets_bounded_upscale(self):
        word = Image.new('RGB', (60,12), 'white')
        points = [np.array(p) for p in ((0,0),(60,0),(60,12),(0,12))]
        variants, quality = word_variants(word, points, 200000)
        self.assertIn('UPSCALE_SMALL_TEXT', quality['operations'])
        self.assertLessEqual(sum(im.width*im.height for _,im in variants), 200000)

    def test_rotation_is_source_geometry_driven(self):
        word = Image.new('RGB', (20,60), 'white')
        points = [np.array(p) for p in ((20,0),(20,60),(0,60),(0,0))]
        _, quality = word_variants(word, points, 200000)
        self.assertIn('ROTATE_FROM_SOURCE_POLYGON', quality['operations'])
