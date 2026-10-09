"""Coding-pass regressions: intentionally not executed during implementation."""
import unittest
from src.evidence.completeness import requirement_audit
from tests.evidence.test_evidence import fixture


class RequirementCompletenessTests(unittest.TestCase):
    def audit(self, text, kind='compaction', unit='%'):
        _, tokens = fixture(text, 'compaction')
        return requirement_audit({'source_token_ids':['t1'], 'kind':kind, 'unit':unit}, tokens)

    def test_truncated_standard_is_not_a_complete_requirement(self):
        result = self.audit('Fill shall reach 90% relative compaction per ASTM D')
        self.assertIn('INCOMPLETE_STANDARD_REFERENCE', result['reason_codes'])

    def test_missing_subject_is_unresolved(self):
        result = self.audit('Shall be at least 90%.')
        self.assertIn('REQUIREMENT_SUBJECT_UNRESOLVED', result['reason_codes'])

    def test_complete_requirement_retains_full_context_citations(self):
        result = self.audit('Fill shall reach 90% relative compaction per ASTM D 1557.')
        self.assertEqual(result['reason_codes'], [])
        self.assertIn('ASTM D 1557', result['context_citations'][0]['text'])
