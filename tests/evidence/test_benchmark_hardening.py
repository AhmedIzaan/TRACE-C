"""Controlled extraction regressions; never benchmark reference generation."""
import copy
import unittest

from src.evidence.extract_evidence import collect_evidence, extract_candidate
from src.evidence.grounding import verify_claim
from tests.evidence.test_evidence import fixture


class NativeNotationTests(unittest.TestCase):
    def check(self, text, concept, wanted):
        candidate, tokens = fixture(text, concept)
        found = [r for r in collect_evidence([candidate], tokens) if r['status'] == 'FOUND']
        self.assertTrue(set(wanted).issubset({(r['kind'], r['value'], r['unit']) for r in found}))
        for record in found:
            self.assertTrue(verify_claim(record, record['source_context'], tokens))
            altered = copy.deepcopy(record)
            altered['value'] = '999'
            self.assertFalse(verify_claim(altered, altered['source_context'], tokens))

    def test_concrete_clause(self):
        self.check('Concrete shall be normal weight concrete with an ultimate 28-day compressive strength of at least 3,000 PSI.',
                   'concrete_strength', [('concrete_strength', '3000', 'psi')])

    def test_footing_compound_subject_and_architectural_length(self):
        self.check('Footings shall bear on compacted soil or bedrock and shall extend at least 1\'-0" below finish grade or floor line, whichever is lower.',
                   'footing', [('footing_embedment', '12', 'in')])

    def test_slab_bar_and_spacing_are_distinct(self):
        text = 'Slab on grade consists of 4" thick concrete reinforced with #4 at 18" OC each way on slab mid-depth.'
        self.check(text, 'slab', [('slab_thickness', '4', 'in'), ('reinforcement_size', '4', 'US_bar_number'),
                                  ('reinforcement_spacing', '18', 'in')])

    def test_reference_joint_dimensions_and_invalid_notation_not_promoted(self):
        for text, concept in [('Slab on grade, see note #3', 'slab'),
                              ('1/2" premolded joint, footing width see plan', 'footing'),
                              ('Footings shall extend 1\'-18" below grade.', 'footing'),
                              ('Footings shall extend 1\'-0" x 2\'-0" below grade.', 'footing'),
                              ('Concrete strength is 3000 psi to 4500 psi', 'concrete_strength')]:
            candidate, tokens = fixture(text, concept)
            self.assertFalse(any(r['status'] == 'FOUND' and r['unit'] for r in extract_candidate(candidate, tokens)))

    def test_production_collection_merges_duplicate_evidence(self):
        candidate, tokens = fixture('Site class is B', 'site_class')
        other = {**candidate, 'candidate_id': 'c2', 'evidence_type': 'seismic_parameter'}
        found = [r for r in collect_evidence([candidate, other], tokens) if r['status'] == 'FOUND']
        self.assertEqual(len(found), 1)
        self.assertEqual(set(found[0]['source_candidate_ids']), {'c1', 'c2'})

    def test_sentence_local_density_and_explicit_basis(self):
        for statement, basis in [('Retaining wall backfill should be compacted to a minimum of 90% relative compaction.', 'RELATIVE_COMPACTION'),
                                 ('All fill material shall be compacted to 90 percent of maximum density.', 'MAXIMUM_DENSITY'),
                                 ('Trench backfill shall be mechanically compacted to a relative density of 90%.', 'RELATIVE_DENSITY')]:
            candidate, tokens = fixture('Drainage should be provided. ' + statement, 'compaction')
            record = next(r for r in extract_candidate(candidate, tokens) if r['kind'] == 'compaction')
            self.assertEqual((record['status'], record['value'], record['parameter']), ('FOUND', '90', basis))
            self.assertTrue(verify_claim(record, record['source_context'], tokens))
        candidate, tokens = fixture('If directed by the engineer, compact to 90% relative density.', 'compaction')
        self.assertTrue(all(r['status'] != 'FOUND' for r in extract_candidate(candidate, tokens)))

    def test_conditional_base_does_not_authorize_an_unqualified_maximum(self):
        text = 'If approved, allowable bearing pressure is 2000 psf. This value may be increased to a maximum value of 5000 psf.'
        candidate, tokens = fixture(text, 'allowable_bearing_pressure')
        self.assertFalse(any(r['status']=='FOUND' for r in extract_candidate(candidate,tokens)))

    def test_conditional_maximum_binds_only_to_explicit_base(self):
        text = 'An allowable bearing capacity of 3,000 psf may be used for perimeter footings. This value may be increased by 750 psf for each additional foot in width to a maximum value of 5,000 psf.'
        candidate, tokens = fixture(text, 'allowable_bearing_pressure')
        records = extract_candidate(candidate, tokens)
        self.assertEqual({(r['value'], r['parameter']) for r in records if r['status'] == 'FOUND'}, {('3000', None), ('5000', 'MAXIMUM')})
        for record in records:
            self.assertTrue(verify_claim(record, record['source_context'], tokens))
            self.assertFalse(record['comparison_ready'])
        candidate, tokens = fixture('Drain pressure is 300 psf. This value may be increased to a maximum value of 5,000 psf.', 'allowable_bearing_pressure')
        self.assertTrue(all(r['status'] != 'FOUND' for r in extract_candidate(candidate, tokens)))
