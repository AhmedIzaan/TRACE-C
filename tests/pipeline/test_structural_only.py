"""Controlled workflow safeguards; artificial fixtures are not OCR accuracy truth."""
import json
import tempfile
import unittest
from pathlib import Path

from src.evidence.extract_evidence import digest, extract_candidate
from src.evidence.proposals import build_proposals
from src.evidence.validate_evidence import validate_run
from src.ingestion.document_pair import create_structural_input
from src.ocr.integration import IntegratedOCRConfig, run_pair_ocr
from src.pipeline.run_structural import run_structural
from tests.evidence.test_evidence import fixture
from tests.ocr.test_integration import make_pdf, records


class StructuralOnlyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pdf = self.root / 'structural.pdf'
        self.output = self.root / 'result'
        (self.root / 'benchmarks/ocr').mkdir(parents=True)
        (self.root / 'benchmarks/ocr/benchmark_manifest.csv').write_text('document_sha256,split\n')
        make_pdf(self.pdf, ['GENERAL STRUCTURAL NOTES: Foundation construction shall use '
                            'the allowable bearing pressure of 2,000 psf.'])

    def run_native(self):
        return run_structural(self.pdf, self.output, project_id='controlled',
                              workspace=self.root, secondary='none')

    def test_standalone_native_layers_validate_without_geotechnical_input(self):
        result = self.run_native()
        self.assertEqual(result['input_scope'], 'STRUCTURAL_ONLY')
        self.assertFalse(result['comparison_performed'])
        self.assertNotIn('geotechnical', result['source'])
        evidence_dir = self.output / 'normalized_evidence'
        canonical = records(evidence_dir / 'normalized_evidence.jsonl')
        confirmed = records(evidence_dir / 'confirmed_evidence.jsonl')
        proposals = records(evidence_dir / 'evidence_proposals.jsonl')
        self.assertTrue(confirmed)
        self.assertEqual(confirmed, [r for r in canonical if r['status'] == 'FOUND'])
        self.assertTrue(proposals)
        self.assertTrue(all(p['status'] == 'PROPOSED_UNVERIFIED' and
                            not p['comparison_ready'] for p in proposals))
        self.assertEqual({r['role'] for r in canonical}, {'structural'})
        self.assertTrue(validate_run(evidence_dir, workspace=self.root)['valid'])

    def test_single_input_rejects_geotechnical_guidance(self):
        report = create_structural_input(self.pdf, project_id='controlled', workspace=self.root)
        with self.assertRaisesRegex(ValueError, 'geotechnical guidance'):
            run_pair_ocr(report, self.output, workspace=self.root,
                         config=IntegratedOCRConfig(geotechnical_guided=True),
                         cache_root=self.root / 'cache')

    def test_single_input_rejects_geotechnical_page_selector(self):
        report = create_structural_input(self.pdf, project_id='controlled', workspace=self.root)
        with self.assertRaisesRegex(ValueError, 'page selector'):
            run_pair_ocr(report, self.output, workspace=self.root,
                         config=IntegratedOCRConfig(selected_pages=('geotechnical:1',)),
                         cache_root=self.root / 'cache')

    def test_review_only_reading_remains_unconfirmed_but_has_proposal(self):
        candidate, tokens = fixture('Concrete strength is 3000 psi', 'concrete_strength',
                                    role='structural', source='OCR', confidence=.99,
                                    review_action='REVIEW', hypothesis_role='PRIMARY')
        evidence = extract_candidate(candidate, tokens)
        self.assertFalse(any(r['status'] == 'FOUND' for r in evidence))
        proposals = build_proposals([candidate], tokens, evidence)
        self.assertEqual(len(proposals), 1)
        self.assertFalse(proposals[0]['comparison_ready'])
        self.assertEqual(proposals[0]['confirmed_evidence_ids'], [])
        self.assertTrue(proposals[0]['proposed_observations'])

    def test_layer_tampering_is_rejected(self):
        self.run_native()
        evidence_dir = self.output / 'normalized_evidence'
        layer = evidence_dir / 'evidence_proposals.jsonl'
        proposal = records(layer)[0]
        proposal['comparison_ready'] = True
        layer.write_text(json.dumps(proposal) + '\n')
        with self.assertRaisesRegex(ValueError, 'layer integrity'):
            validate_run(evidence_dir, workspace=self.root)

    def rebind_layer_hash(self, evidence_dir, name):
        summary_path = evidence_dir / 'evidence_extraction_summary.json'
        summary = json.loads(summary_path.read_text())
        summary['layer_output_sha256'][name] = digest(evidence_dir / name)
        summary_path.write_text(json.dumps(summary))

    def test_rehashed_proposal_still_must_match_source(self):
        self.run_native()
        evidence_dir = self.output / 'normalized_evidence'
        layer = evidence_dir / 'evidence_proposals.jsonl'
        proposals = records(layer)
        proposals[0]['comparison_ready'] = True
        layer.write_text(''.join(json.dumps(p) + '\n' for p in proposals))
        self.rebind_layer_hash(evidence_dir, layer.name)
        with self.assertRaisesRegex(ValueError, 'Proposals differ'):
            validate_run(evidence_dir, workspace=self.root)

    def test_rehashed_confirmed_layer_still_must_be_exact_subset(self):
        self.run_native()
        evidence_dir = self.output / 'normalized_evidence'
        layer = evidence_dir / 'confirmed_evidence.jsonl'
        layer.write_text('')
        self.rebind_layer_hash(evidence_dir, layer.name)
        with self.assertRaisesRegex(ValueError, 'Confirmed layer differs'):
            validate_run(evidence_dir, workspace=self.root)


if __name__ == '__main__':
    unittest.main()
