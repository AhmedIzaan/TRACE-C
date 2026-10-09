import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.evidence.extract_evidence import extract_candidate, extract_run, digest
from src.evidence.grounding import verify_claim
from src.evidence.schema import validate_record
from src.evidence.validate_evidence import validate_run
from src.ingestion.document_pair import create_explicit_pair
from src.ocr.integration import IntegratedOCRConfig, run_pair_ocr
from src.pipeline.run_pipeline import run_pipeline
from tests.ocr.test_integration import make_pdf


def fixture(text, concept, **updates):
    token = {"token_id": "t1", "text": text, "project_id": "unit_fixture", "role": "geotechnical",
             "document_id": "d", "document_name": "fixture.pdf", "document_sha256": "a" * 64,
             "source_path": "fixture.pdf", "page_number": 1, "coordinate_frame": "ROTATED_PAGE_POINTS",
             "polygon_pdf": [[0, 0], [100, 0], [100, 20], [0, 20]], "confidence": None,
             "engine": "native_pdf_text", "source": "NATIVE_PDF_TEXT", "hypothesis_role": "PRIMARY",
             "review_action": "NATIVE_NOT_SCORED"}
    token.update(updates)
    candidate = {**token, "candidate_id": "c1", "evidence_type": concept, "source_text": text,
                 "source_token_ids": ["t1"], "extracted_values": [{"value": "FAKE", "unit": "FAKE"}]}
    return candidate, {"t1": token}


class GroundedRulesTests(unittest.TestCase):
    def extract(self, text, concept, **kwargs):
        candidate, tokens = fixture(text, concept, **kwargs)
        records = extract_candidate(candidate, tokens)
        for record in records:
            validate_record(record)
        return records

    def test_supported_explicit_numeric_families(self):
        cases = [
            ('Allowable "net" bearing capacity of 1,500 pounds per square foot (psf)', "allowable_bearing_pressure", "bearing_pressure", "1500", "psf"),
            ("Minimum footing width is 2 feet.", "footing_width", "footing_width", "24", "in"),
            ("Footings shall be a minimum of 18 inches wide.", "footing", "footing_width", "18", "in"),
            ("Footings shall extend at least 12 inches into compacted fill.", "footing_embedment", "footing_embedment", "12", "in"),
            ("Foundation bottom elevation: 123.45 feet.", "elevation", "foundation_elevation", "1481.4", "in"),
            ("Compact to 95% relative compaction.", "compaction", "compaction", "95", "%"),
            ("SDS = 0.75 g.", "seismic_parameter", "seismic_parameter", "0.75", "g"),
            ("Concrete compressive strength to be 4.5 ksi.", "concrete_strength", "concrete_strength", "4500", "psi"),
            ("Provide #4 bars.", "reinforcement", "reinforcement_size", "4", "US_bar_number"),
            ("Rebar @ 12 inches o.c.", "reinforcement", "reinforcement_spacing", "12", "in"),
            ("Slab shall be 6 inches thick.", "slab", "slab_thickness", "6", "in"),
        ]
        for text, concept, kind, value, unit in cases:
            with self.subTest(text=text):
                record = next(r for r in self.extract(text, concept) if r["kind"] == kind)
                self.assertEqual((record["status"], record["value"], record["unit"]), ("FOUND", value, unit))
                self.assertEqual(record["citations"][0]["confidence"], None)

    def test_reference_and_category_families(self):
        for text, concept, kind, value in [("Site class is D", "site_class", "site_class", "D"),
                ("See sheet S-2.1", "reference", "sheet_reference", "S-2.1"),
                ("See detail 3/S-1", "reference", "detail_reference", "3/S-1"),
                ("See section A-A", "reference", "section_reference", "A-A"),
                ("Revision 2", "reference", "revision_reference", "2")]:
            with self.subTest(text=text):
                record = self.extract(text, concept)[0]
                self.assertEqual((record["status"], record["kind"], record["value"]), ("FOUND", kind, value))

    def test_missing_units_headers_and_unrelated_numbers_abstain(self):
        for text, concept in [("Concrete compressive strength 4500", "concrete_strength"),
                ("f'c (psi)", "concrete_strength"), ("S1 greater than 0.2g", "seismic_parameter"),
                ("Remove 2 feet below footings", "footing_embedment"),
                ("Increase bearing 85 psf for each additional 6 inches footing width", "footing_width"),
                ("Slab notes .... 14", "slab"), ("Groundwater 20 feet", "groundwater")]:
            with self.subTest(text=text):
                self.assertTrue(all(r["status"] == "ABSTAIN" and r["value"] is None for r in self.extract(text, concept)))

    def test_competing_values_abstain_without_leaking_proposals(self):
        records = self.extract("Concrete strength is 3000 psi; concrete strength is 4500 psi", "concrete_strength")
        self.assertEqual(len(records), 2)
        self.assertTrue(all(r["status"] == "AMBIGUOUS" and r["value"] is None and r["unit"] is None for r in records))
        self.assertEqual({r["raw_value"] for r in records}, {"3000", "4500"})
        candidate, tokens = fixture("Concrete strength is 3000 psi; concrete strength is 4500 psi", "concrete_strength")
        altered = {**records[0], "status": "FOUND", "value": "3000", "unit": "psi", "reason_codes": []}
        self.assertFalse(verify_claim(altered, candidate["source_text"], tokens))

    def test_condition_negation_range_and_comparative_do_not_become_design_values(self):
        cases = [("If foundation changes, allowable bearing pressure is 2000 psf", "allowable_bearing_pressure"),
                 ("Where S1 exceeds 0.2 g and Site Class is D", "site_class"),
                 ("T-heads greater than #11 bar size shall not be used", "reinforcement"),
                 ("Concrete strength is 3000 psi to 4500 psi", "concrete_strength"),
                 ("Minimum footing width is 2 feet 6 inches", "footing_width")]
        for text, concept in cases:
            with self.subTest(text=text):
                self.assertTrue(all(r["status"] != "FOUND" for r in self.extract(text, concept)))

    def test_unsafe_hypotheses_and_ocr_abstain(self):
        for updates in ({"review_action": "REVIEW"}, {"review_action": "ABSTAIN"},
                        {"hypothesis_role": "SECONDARY"}, {"hypothesis_role": "NATIVE_FALLBACK"},
                        {"source": "OCR", "review_action": "UNCHECKED", "confidence": .999}):
            with self.subTest(updates=updates):
                records = self.extract("Concrete strength is 4500 psi", "concrete_strength", **updates)
                self.assertEqual(records[0]["status"], "ABSTAIN")
        accepted = self.extract("Concrete strength is 4500 psi", "concrete_strength",
                                source="OCR", review_action="KEEP_PRIMARY", confidence=.99)
        self.assertEqual(accepted[0]["status"], "FOUND")

    def test_both_roles_share_schema_and_fake_baseline_hints_are_ignored(self):
        geo = self.extract("Allowable bearing pressure is 2000 psf", "allowable_bearing_pressure")[0]
        structural = self.extract("Allowable bearing pressure is 2000 psf", "allowable_bearing_pressure", role="structural")[0]
        self.assertEqual(set(geo), set(structural))
        self.assertEqual(geo["value"], "2000")
        self.assertFalse(geo["engineering_verified"])

    def test_invented_value_unit_quote_and_offsets_are_rejected(self):
        candidate, tokens = fixture("Concrete strength is 12000 psi", "concrete_strength")
        record = extract_candidate(candidate, tokens)[0]
        self.assertTrue(verify_claim(record, candidate["source_text"], tokens))
        for field, value in [("value", "2000"), ("raw_value", "2000"), ("unit", "ksi"), ("quote", "Concrete strength is 2000 psi")]:
            altered = {**record, field: value}
            self.assertFalse(verify_claim(altered, candidate["source_text"], tokens))
        altered = copy.deepcopy(record)
        altered["citations"][0]["normalized_character_start"] = 1
        self.assertFalse(verify_claim(altered, candidate["source_text"], tokens))
        altered = copy.deepcopy(record)
        altered["citations"][0]["polygon_pdf"][0][0] = 50
        self.assertFalse(verify_claim(altered, candidate["source_text"], tokens))

    def test_missing_duplicate_and_mismatched_candidate_citations_abstain(self):
        for updates in ({"source_token_ids": ["missing"]}, {"source_token_ids": ["t1", "t1"]},
                        {"source_text": "Concrete strength is 9000 psi"}, {"document_sha256": "b" * 64}):
            candidate, tokens = fixture("Concrete strength is 4500 psi", "concrete_strength")
            candidate.update(updates)
            self.assertEqual(extract_candidate(candidate, tokens)[0]["status"], "ABSTAIN")

    def test_all_citation_metadata_is_bound_to_authoritative_tokens(self):
        metadata = {"source": "NATIVE_PDF_TEXT", "engine_version": "1.0",
                    "model_name": "fixture", "model_version": "v1", "region_id": "r1",
                    "line_id": "l1", "tile_id": "tile1", "table_id": "table1",
                    "table_row_index": 0, "table_column_index": 0,
                    "table_row_span": 1, "table_column_span": 1}
        for populated in (False, True):
            candidate, tokens = fixture("Concrete strength is 4500 psi", "concrete_strength",
                                        **(metadata if populated else {}))
            record = extract_candidate(candidate, tokens)[0]
            self.assertTrue(verify_claim(record, record["source_context"], tokens))
            for key in record["citations"][0]:
                for remove in (False, True):
                    with self.subTest(populated=populated, key=key, remove=remove):
                        altered = copy.deepcopy(record)
                        if remove:
                            del altered["citations"][0][key]
                        else:
                            altered["citations"][0][key] = "FORGED_TEST_ONLY"
                        self.assertFalse(verify_claim(altered, record["source_context"], tokens))

    def test_claim_cannot_borrow_identical_text_from_another_source(self):
        candidate, tokens = fixture("Concrete strength is 4500 psi", "concrete_strength")
        record = extract_candidate(candidate, tokens)[0]
        for key, value in (("page_number", 2), ("document_sha256", "b" * 64),
                           ("role", "structural"), ("source_path", "other.pdf")):
            with self.subTest(key=key):
                tokens["t2"] = {**tokens["t1"], "token_id": "t2", key: value}
                altered = copy.deepcopy(record)
                altered["source_token_ids"] = ["t2"]
                self.assertFalse(verify_claim(altered, record["source_context"], tokens))
                altered["citations"][0]["token_id"] = "t2"
                self.assertFalse(verify_claim(altered, record["source_context"], tokens))
        for ids in ([], ["t1", "t1"], ["missing"]):
            altered = {**record, "source_token_ids": ids}
            self.assertFalse(verify_claim(altered, record["source_context"], tokens))

    def test_repeated_text_cannot_substitute_another_span_or_duplicate_citation(self):
        text = "Concrete strength is 4500 psi; concrete strength is 4500 psi"
        candidate, tokens = fixture(text, "concrete_strength")
        records = extract_candidate(candidate, tokens)
        self.assertEqual([r["status"] for r in records], ["FOUND", "FOUND"])
        altered = copy.deepcopy(records[0])
        altered["citations"] = records[1]["citations"]
        self.assertFalse(verify_claim(altered, text, tokens))
        altered = copy.deepcopy(records[0])
        altered["citations"] *= 2
        self.assertFalse(verify_claim(altered, text, tokens))

    def test_boolean_cannot_impersonate_numeric_citation_metadata(self):
        candidate, tokens = fixture("Concrete strength is 4500 psi", "concrete_strength",
                                    table_row_span=1)
        record = extract_candidate(candidate, tokens)[0]
        for field in ("table_row_span", "normalized_character_start"):
            altered = copy.deepcopy(record)
            altered["citations"][0][field] = bool(altered["citations"][0][field])
            self.assertFalse(verify_claim(altered, record["source_context"], tokens))
        altered = copy.deepcopy(record)
        altered["citations"][0]["polygon_pdf"][0][0] = False
        self.assertFalse(verify_claim(altered, record["source_context"], tokens))

    def test_no_cross_line_or_cross_cell_unit_borrowing(self):
        candidate, tokens = fixture("Concrete strength is", "concrete_strength", source="OCR", review_action="KEEP_PRIMARY", line_id="line1")
        tokens["t2"] = {**tokens["t1"], "token_id": "t2", "text": "4500 psi", "line_id": "line2"}
        candidate.update(source_token_ids=["t1", "t2"], source_text="Concrete strength is 4500 psi")
        self.assertEqual(extract_candidate(candidate, tokens)[0]["status"], "ABSTAIN")
        tokens["t2"]["line_id"] = "line1"
        record = extract_candidate(candidate, tokens)[0]
        self.assertEqual(record["status"], "FOUND")
        self.assertEqual(len(record["citations"]), 2)
        for token in tokens.values():
            token.update(line_id=None, table_id="table1", table_row_index=0, table_column_index=0)
        tokens["t2"]["table_column_index"] = 1
        self.assertEqual(extract_candidate(candidate, tokens)[0]["status"], "ABSTAIN")
        tokens["t2"]["table_column_index"] = 0
        self.assertEqual(extract_candidate(candidate, tokens)[0]["status"], "FOUND")

    def test_notes_do_not_borrow_unrelated_shall(self):
        self.assertEqual(self.extract("Foundation enclosure. Muffler shall be outside.", "foundation_note")[0]["status"], "ABSTAIN")
        self.assertEqual(self.extract("Bars from a slab terminating at a support shall extend through the joint.", "slab")[0]["status"], "ABSTAIN")
        record = self.extract("Foundation excavations shall be inspected by the geotechnical engineer.", "foundation_note")[0]
        self.assertEqual(record["status"], "FOUND")
        self.assertFalse(record["comparison_ready"])

    def test_qualifier_is_cited_and_dry_density_basis_is_not_a_maximum_limit(self):
        record = self.extract("Compact to at least 90% of the maximum dry density", "compaction")[0]
        self.assertEqual(record["qualifier"].strip(), "at least")
        self.assertIn("at least", record["quote"])
        self.assertIn("at least", record["citations"][0]["text"])
        record = self.extract("Compact to 90% of the maximum dry density", "compaction")[0]
        self.assertIsNone(record["qualifier"])

    def test_compaction_approximation_and_bounds_remain_in_citations(self):
        for qualifier in ("approximately", "approx.", "about", "roughly", "minimum of",
                          "maximum of", "at least", "not less than",
                          "minimum of approximately"):
            with self.subTest(qualifier=qualifier):
                record = self.extract(f"Compact to {qualifier} 90% relative compaction.", "compaction")[0]
                self.assertEqual(record["status"], "FOUND")
                self.assertEqual(record["qualifier"], qualifier)
                self.assertIn(qualifier, record["quote"])
                self.assertIn(qualifier, record["citations"][0]["text"])
                self.assertEqual(record["value"], "90")

    def test_lab_compaction_is_preserved_for_review_not_construction_comparison(self):
        for text in ("The compacted sample was remolded to approximately 90% of the maximum dry density.",
                     "The soil specimen used in the shear box was a ring sample remolded to approximately 90% relative compaction.",
                     "A remoulded sample had approximately 90% relative compaction.",
                     "Laboratory testing: compact to 90% relative compaction.",
                     "Direct shear tests used samples at 90% relative compaction.",
                     "Lab tests used 90% relative compaction."):
            with self.subTest(text=text):
                candidate, tokens = fixture(text, "compaction")
                record = extract_candidate(candidate, tokens)[0]
                self.assertEqual(record["status"], "ABSTAIN")
                self.assertEqual(record["raw_value"], "90")
                self.assertEqual(record["raw_unit"], "%")
                self.assertIsNone(record["value"])
                self.assertIsNone(record["unit"])
                self.assertFalse(record["comparison_ready"])
                self.assertEqual(record["reason_codes"], ["NON_DESIGN_LABORATORY_CONTEXT"])
                self.assertEqual(record["applicability"], "LABORATORY_OBSERVATION_NOT_DESIGN_REQUIREMENT")
                self.assertEqual(record["source_context"], text)
                if "approximately" in text:
                    self.assertEqual(record["qualifier"], "approximately")
                forged = {**record, "value": "90", "unit": "%", "status": "FOUND", "reason_codes": []}
                self.assertFalse(verify_claim(forged, text, tokens))

    def test_field_testing_does_not_turn_construction_requirement_into_lab_result(self):
        record = self.extract("Fill shall be compacted to at least 95% relative compaction. Field density testing is required.", "compaction")[0]
        self.assertEqual(record["status"], "FOUND")
        self.assertEqual(record["qualifier"], "at least")
        self.assertFalse(record["comparison_ready"])
        self.assertEqual(record['requirement_context']['status'], 'UNRESOLVED')

    def test_qualifier_handling_does_not_borrow_an_unrelated_backfill_limit(self):
        text = ("Retaining wall backfill should be placed in lifts no greater than eight (8) "
                "inches in thickness and compacted to a minimum of 90% relative compaction.")
        record = self.extract(text, "compaction")[0]
        self.assertEqual(record["status"], "FOUND")
        self.assertEqual(record["qualifier"], "minimum of")

    def test_mixed_lab_and_construction_block_is_conservatively_reviewed(self):
        records = self.extract("Laboratory specimen: 90% relative compaction. Compact fill to at least 95% relative compaction.", "compaction")
        self.assertTrue(all(r["status"] == "ABSTAIN" and not r["comparison_ready"]
                            and r["reason_codes"] == ["NON_DESIGN_LABORATORY_CONTEXT"] for r in records))

    def test_approximate_claim_cannot_be_relabelled_as_exact(self):
        candidate, tokens = fixture("Compact to approximately 90% relative compaction.", "compaction")
        record = extract_candidate(candidate, tokens)[0]
        self.assertTrue(verify_claim(record, record["source_context"], tokens))
        for qualifier in (None, "minimum", "maximum"):
            self.assertFalse(verify_claim({**record, "qualifier": qualifier}, record["source_context"], tokens))

    def test_several_independent_references_are_not_conflicting_values(self):
        records = self.extract("See detail 1 and detail 2 on sheet S-1.", "reference")
        self.assertEqual(len(records), 3)
        self.assertTrue(all(r["status"] == "FOUND" for r in records))

    def test_equivalent_units_and_decimal_precision_do_not_create_conflicts(self):
        records = self.extract("Concrete strength is 4500 psi; concrete strength is 4.5 ksi", "concrete_strength")
        self.assertTrue(all(r["status"] == "FOUND" and r["value"] == "4500" for r in records))
        record = self.extract("Minimum footing width is 0.12345678901234567890123456789 feet", "footing_width")[0]
        self.assertEqual(record["value"], "1.48148146814814814681481481468")

    def test_failed_source_page_never_supplies_evidence(self):
        records = self.extract("Concrete strength is 4500 psi", "concrete_strength", semantic_page_status="FAILED")
        self.assertEqual(records[0]["status"], "ABSTAIN")


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input = self.root / "module8"
        self.output = self.root / "module9"
        (self.root / "benchmarks/ocr").mkdir(parents=True)
        self.manifest = self.root / "benchmarks/ocr/benchmark_manifest.csv"
        self.manifest.write_text("document_sha256,split\n")
        geo, structural = self.root / "geo.pdf", self.root / "structural.pdf"
        make_pdf(geo, ["GEOTECHNICAL REPORT: Allowable bearing pressure is 2000 psf. Foundation construction and soil support are evaluated."])
        make_pdf(structural, ["STRUCTURAL NOTES: Concrete compressive strength is 4500 psi. See sheet S-1. Footings and foundations must be inspected."])
        self.pair = create_explicit_pair(geo, structural, project_id="controlled", workspace=self.root)
        run_pair_ocr(self.pair, self.input, workspace=self.root, config=IntegratedOCRConfig(secondary="none"), cache_root=self.root / "cache")

    def run_extract(self, **kwargs):
        return extract_run(self.input, self.output, workspace=self.root, **kwargs)

    def test_real_artifact_contract_reproducibility_and_review_queue(self):
        summary = self.run_extract()
        first = {p.name: p.read_bytes() for p in self.output.iterdir()}
        self.assertGreater(summary["status_counts"]["FOUND"], 0)
        self.run_extract(overwrite=True)
        self.assertEqual(first, {p.name: p.read_bytes() for p in self.output.iterdir()})
        records = [json.loads(s) for s in (self.output / "normalized_evidence.jsonl").read_text().splitlines()]
        self.assertEqual({r["role"] for r in records}, {"geotechnical", "structural"})
        self.assertTrue(any(r["kind"] == "sheet_reference" for r in records))
        review = [json.loads(s) for s in (self.output / "evidence_review_queue.jsonl").read_text().splitlines()]
        self.assertTrue(all(r["status"] != "FOUND" for r in review))
        self.assertTrue(validate_run(self.output, workspace=self.root)["valid"])

    def test_validator_rejects_output_tampering(self):
        self.run_extract()
        (self.output / "normalized_evidence.jsonl").write_text("{}\n")
        with self.assertRaisesRegex(ValueError, "output hash"):
            validate_run(self.output, workspace=self.root)

    def test_validator_rejects_forged_metadata_even_with_recomputed_hashes(self):
        self.run_extract()
        path = self.output / "normalized_evidence.jsonl"
        original = path.read_text()
        summary_path = self.output / "evidence_extraction_summary.json"
        summary = json.loads(summary_path.read_text())
        for key in ("source", "engine_version", "model_name", "model_version", "region_id",
                    "line_id", "tile_id", "table_id", "table_row_index", "table_column_index",
                    "table_row_span", "table_column_span"):
            with self.subTest(key=key):
                rows = [json.loads(s) for s in original.splitlines()]
                found = next(r for r in rows if r["status"] == "FOUND")
                found["citations"][0][key] = "FORGED_TEST_ONLY"
                path.write_text("".join(json.dumps(r) + "\n" for r in rows))
                summary["output_sha256"][path.name] = digest(path)
                summary_path.write_text(json.dumps(summary))
                with self.assertRaisesRegex(ValueError, "Literal grounding failed"):
                    validate_run(self.output, workspace=self.root)

    def test_validator_rejects_forged_applicability_with_recomputed_output_hash(self):
        self.run_extract()
        path = self.output / "normalized_evidence.jsonl"
        rows = [json.loads(s) for s in path.read_text().splitlines()]
        bearing = next(r for r in rows if r["kind"] == "bearing_pressure" and r["status"] == "FOUND")
        bearing["applicability_context"]["design_clauses"][0]["text"] = "FORGED_TEST_ONLY"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        summary_path = self.output / "evidence_extraction_summary.json"
        summary = json.loads(summary_path.read_text())
        summary["output_sha256"][path.name] = digest(path)
        summary_path.write_text(json.dumps(summary))
        with self.assertRaisesRegex(ValueError, "applicability context differs"):
            validate_run(self.output, workspace=self.root)

    def test_artifact_hash_tampering_fails_before_output(self):
        (self.input / "evidence_candidates.jsonl").write_text("{}\n")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.run_extract()
        self.assertFalse(self.output.exists())

    def test_pdf_hash_tampering_fails_before_output(self):
        (self.root / "geo.pdf").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Source PDF hash"):
            self.run_extract()
        self.assertFalse(self.output.exists())

    def test_holdout_guard_is_document_hash_based(self):
        self.manifest.write_text("document_sha256,split\n" + self.pair.structural.document_sha256 + ",HOLDOUT\n")
        with self.assertRaisesRegex(ValueError, "holdout"):
            self.run_extract()
        self.assertFalse(self.output.exists())

    def test_explicit_final_evaluation_preserves_holdout_authorization(self):
        self.manifest.write_text("document_sha256,split\n" + self.pair.structural.document_sha256 + ",HOLDOUT\n")
        summary = self.run_extract(allow_holdout=True)
        self.assertTrue(summary["holdout_evaluation"])
        self.assertTrue(validate_run(self.output, workspace=self.root)["valid"])

    def test_overwrite_guard_preserves_unrelated_file(self):
        self.output.mkdir()
        unrelated = self.output / "notes.txt"
        unrelated.write_text("user data")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            self.run_extract(overwrite=True)
        self.assertEqual(unrelated.read_text(), "user data")

    def test_input_output_overlap_guard(self):
        with self.assertRaisesRegex(ValueError, "Module 8 inputs"):
            extract_run(self.input, self.input, workspace=self.root)

    def test_duplicate_token_and_outside_polygon_fail_closed(self):
        path = self.input / "ocr_tokens.jsonl"
        original = path.read_text()
        for mode in ("duplicate", "polygon"):
            with self.subTest(mode=mode):
                rows = [json.loads(s) for s in original.splitlines()]
                if mode == "duplicate":
                    rows.append(rows[0])
                else:
                    rows[0]["polygon_pdf"][0][0] = 99999
                path.write_text("".join(json.dumps(r) + "\n" for r in rows))
                summary_path = self.input / "ocr_run_summary.json"
                summary = json.loads(summary_path.read_text())
                summary["output_sha256"]["ocr_tokens.jsonl"] = digest(path)
                summary_path.write_text(json.dumps(summary))
                with self.assertRaises(ValueError):
                    self.run_extract()
                self.assertFalse(self.output.exists())

    def test_pipeline_opt_in_and_summary(self):
        with patch("src.pipeline.run_pipeline.Path.cwd", return_value=self.root):
            result = run_pipeline(None, self.root / "pipeline", geotechnical_pdf=self.root / "geo.pdf",
                                  structural_pdf=self.root / "structural.pdf", project_id="controlled",
                                  integrated_ocr=IntegratedOCRConfig(secondary="none"), extract_evidence=True)
        self.assertIn("evidence", result)
        self.assertTrue((self.root / "pipeline/normalized_evidence/normalized_evidence.jsonl").is_file())

    def test_pipeline_flag_requires_token_stage(self):
        with self.assertRaisesRegex(ValueError, "token citations"):
            run_pipeline(None, self.root / "pipeline", extract_evidence=True)
