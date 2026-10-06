"""Controlled array-layout regressions; no models/downloads or OCR truth required."""
import importlib.util
import unittest
from types import SimpleNamespace

from src.ocr.doctr_backend import _PositiveStridePreprocessor, _guard_preprocessors


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional NumPy runtime is absent")
class DocTRLayoutTests(unittest.TestCase):
    def test_negative_singleton_stride_is_copied_even_when_contiguous_flag_is_true(self):
        import numpy as np
        original = np.arange(15, dtype=np.uint8).reshape(1, 5, 3)[::-1]
        self.assertTrue(original.flags.c_contiguous)
        self.assertTrue(any(stride < 0 for stride in original.strides))
        self.assertTrue(any(stride < 0 for stride in np.ascontiguousarray(original).strides))
        def delegate(images):
            result = images[0]
            self.assertTrue(all(stride >= 0 for stride in result.strides))
            np.testing.assert_array_equal(result, original)
            self.assertEqual(result.shape, original.shape)
            self.assertEqual(result.dtype, original.dtype)
            return result
        _PositiveStridePreprocessor(delegate)([original])

    def test_rotated_and_read_only_inputs_keep_pixels_and_shape(self):
        import numpy as np
        original = np.arange(60, dtype=np.uint8).reshape(4, 5, 3)
        for angle in (0, 1, 2, 3):
            image = np.rot90(original, angle)
            image.flags.writeable = False
            result = _PositiveStridePreprocessor(lambda x: x)(image)
            self.assertTrue(result.flags.writeable)
            self.assertTrue(all(stride >= 0 for stride in result.strides))
            np.testing.assert_array_equal(result, image)

    def test_wrapping_is_scoped_idempotent_and_preserves_preprocessor_attributes(self):
        delegate = SimpleNamespace(resize="original-resize")
        nodes = {name: SimpleNamespace(pre_processor=delegate) for name in
                 ("det_predictor", "reco_predictor", "crop_orientation_predictor", "page_orientation_predictor")}
        predictor = SimpleNamespace(**nodes)
        _guard_preprocessors(predictor)
        _guard_preprocessors(predictor)
        for node in nodes.values():
            self.assertIs(node.pre_processor.delegate, delegate)
            self.assertEqual(node.pre_processor.resize, "original-resize")

    @unittest.skipUnless(importlib.util.find_spec("torch"), "Optional Torch runtime is absent")
    def test_real_torch_child_module_guard_copies_negative_strides(self):
        import numpy as np
        import torch
        class Preprocessor(torch.nn.Module):
            resize = "original-resize"
            def forward(self, images):
                return torch.from_numpy(images[0])
        node = torch.nn.Module()
        node.pre_processor = Preprocessor()
        predictor = SimpleNamespace(reco_predictor=node)
        _guard_preprocessors(predictor)
        _guard_preprocessors(predictor)
        image = np.arange(15, dtype=np.uint8).reshape(1, 5, 3)[::-1]
        tensor = node.pre_processor([image])
        np.testing.assert_array_equal(tensor.numpy(), image)
        self.assertEqual(node.pre_processor.resize, "original-resize")


if __name__ == "__main__":
    unittest.main()
