"""Separate observed accuracy from untested coverage and operational failures."""
from collections import Counter


def coverage_metrics(rows):
    completed = [r for r in rows if r['tested']]
    def counts(group):
        tp, fp, fn = (sum(r[k] for r in group) for k in ('true_positives','false_positives','false_negatives'))
        return {'cases': len(group), 'expected_facts': tp+fn,
                'true_positives': tp, 'false_positives': fp, 'false_negatives': fn,
                'precision': tp/(tp+fp) if tp+fp else None,
                'recall': tp/(tp+fn) if tp+fn else None}
    omitted = [r for r in rows if str(r['status']).startswith('NOT_RUN')]
    failed = [r for r in rows if not r['tested'] and r not in omitted]
    reasons = Counter()
    for row in completed:
        reasons.update(row.get('abstention_reasons', {}))
    return {'completed_cases_only': counts(completed),
            'coverage_fraction': len(completed)/len(rows) if rows else None,
            'untested_case_ids': [r['case_id'] for r in rows if not r['tested']],
            'not_run_cases': len(omitted), 'failed_or_empty_cases': len(failed),
            'not_run_expected_facts': sum(r['true_positives']+r['false_negatives'] for r in omitted),
            'failure_case_ids': [r['case_id'] for r in failed],
            'completed_abstention_reasons': dict(sorted(reasons.items())),
            'release_gate': 'NOT_EVALUATED_REQUIRES_INDEPENDENT_AND_BLIND_VALIDATION',
            'warning': 'Completed-case accuracy excludes failures and untested cases; always report coverage alongside it.'}
