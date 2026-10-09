import unittest
from src.evaluation.coverage import coverage_metrics


class CoverageMetricsTests(unittest.TestCase):
    def test_unrun_and_failed_cases_are_not_successful_negative_controls(self):
        rows = [{'case_id':'a','status':'SUCCEEDED','tested':True,'true_positives':1,'false_positives':0,'false_negatives':1},
                {'case_id':'b','status':'NOT_RUN_CASE_FILTER','tested':False,'true_positives':0,'false_positives':0,'false_negatives':3},
                {'case_id':'c','status':'TIMEOUT','tested':False,'true_positives':0,'false_positives':0,'false_negatives':2}]
        result = coverage_metrics(rows)
        self.assertEqual(result['completed_cases_only']['recall'], .5)
        self.assertEqual(result['not_run_expected_facts'], 3)
        self.assertEqual(result['failure_case_ids'], ['c'])
        self.assertEqual(result['coverage_fraction'], 1/3)
