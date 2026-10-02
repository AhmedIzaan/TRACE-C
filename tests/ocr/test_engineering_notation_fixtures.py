import json
import unittest
from pathlib import Path


FIXTURE_PATH = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "ocr"
    / "engineering_notation_cases.jsonl"
)
REQUIRED_CATEGORIES = {
    "bearing_pressure",
    "compaction",
    "concrete_strength",
    "elevation",
    "footing_width",
    "groundwater",
    "lateral_earth_pressure",
    "reinforcement",
    "seismic_parameter",
    "site_class",
}


class EngineeringNotationFixtureTests(unittest.TestCase):
    def load_cases(self) -> list[dict]:
        return [
            json.loads(line)
            for line in FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def test_fixture_schema_and_identifiers(self):
        cases = self.load_cases()
        identifiers = set()
        required = {
            "case_id",
            "text",
            "category",
            "expected_numbers",
            "expected_units",
        }
        for case in cases:
            self.assertEqual(set(case), required)
            self.assertIsInstance(case["case_id"], str)
            self.assertTrue(case["case_id"])
            self.assertNotIn(case["case_id"], identifiers)
            identifiers.add(case["case_id"])
            self.assertIsInstance(case["text"], str)
            self.assertTrue(case["text"].strip())
            self.assertIsInstance(case["category"], str)
            self.assertTrue(case["category"])
            self.assertTrue(
                all(isinstance(value, str) for value in case["expected_numbers"])
            )
            self.assertTrue(
                all(isinstance(value, str) for value in case["expected_units"])
            )

    def test_fixture_covers_required_engineering_notation(self):
        self.assertEqual(
            {case["category"] for case in self.load_cases()},
            REQUIRED_CATEGORIES,
        )

    def test_fixture_is_outside_real_benchmark_directory(self):
        benchmark = Path(__file__).resolve().parents[2] / "benchmarks" / "ocr"
        self.assertFalse((benchmark / "synthetic_cases.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
