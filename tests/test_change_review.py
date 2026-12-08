import base64
import hashlib
import json
import unittest

from workbench.change_review import advisory_changes, completeness_review, drift_review, impact_report, regression_report
from workbench.evidence import evidence_report, parse_evidence
from workbench.history import semantic_diff


class ChangeReviewTests(unittest.TestCase):
    def test_advisory_diff_and_regression(self):
        before = {'status': 'approved', 'requirements': [{'id': 'REQ-1', 'policy': 'locked', 'text': 'Allow login after 3 tries'}]}
        after = {'status': 'approved', 'requirements': [{'id': 'REQ-1', 'policy': 'locked', 'text': 'Do not allow login after 4 tries'}]}
        changes = semantic_diff(before, after)
        self.assertIn('behavior', advisory_changes(changes)[0]['classifications'])
        report = regression_report(before, after, changes)
        self.assertFalse(report['passed'])
        exception = {'change_hash': report['findings'][0]['change_hash'], 'reason': 'Approved revision',
                     'approval_evidence': 'decision:test-fixture'}
        self.assertTrue(regression_report(before, after, changes, [exception])['passed'])
        self.assertTrue(regression_report(before, before, [])['passed'])
        stale = regression_report(before, before, [], evidence=[{'verification_state': 'stale', 'requirement_ids': ['REQ-1']}])
        self.assertEqual(stale['findings'][0]['state'], 'stale_evidence')
        removed = {'requirements': []}
        removal = regression_report(before, removed, semantic_diff(before, removed))
        self.assertEqual(drift_review(removed, ['REQ-1'], [], baseline=before, regression=removal),
                         [{'id': 'REQ-1', 'state': 'observed_deviation'}])
        unknown = advisory_changes([{'path': '/requirements/REQ-1/text', 'type': 'modified',
                                     'before': 'Keep the gate open', 'after': 'The gate should stay open'}])
        self.assertEqual(unknown[0]['classifications'], ['unknown'])

    def test_transitive_impact_and_sensitive_completeness(self):
        contract = {'requirements': [{'id': 'R1'}, {'id': 'R2', 'dependencies': ['R1', 'R3']},
                                     {'id': 'R3', 'dependencies': ['R2']}, {'id': 'R4'}],
                    'tasks': [{'id': 'T1', 'requirement_ids': ['R3']}],
                    'engineering_profile': {'classes': ['web'], 'facts': {'sensitive_data': True}}}
        impact = impact_report(contract, ['R1'])
        self.assertEqual([(row['id'], row['distance']) for row in impact['affected']], [('R2', 1), ('R3', 2), ('T1', 3)])
        self.assertIn('dependency_cycle', {row['state'] for row in regression_report(contract, contract, [])['findings']})
        self.assertFalse(completeness_review(contract)['ready'])
        self.assertFalse(completeness_review({})['ready'])
        static = {'engineering_profile': {'classes': ['web'], 'facts': {'client_only': True, 'persistent_data': False}}}
        self.assertEqual(completeness_review(static)['criteria'][1]['state'], 'not_applicable')

    def test_artifact_integrity_and_staleness(self):
        project = {'version': 3, 'requirements': [{'id': 'R1', 'title': 'Fixture'}]}
        report = b'fixture report'
        metadata = {'test_id': 'T-1', 'revision': 'rev1', 'producer': 'fixture', 'scope': 'unit', 'method': 'unittest',
                    'sha256': hashlib.sha256(report).hexdigest(), 'content_base64': base64.b64encode(report).decode()}
        row = {'requirement_id': 'R1', 'status': 'pass', 'source': 'fixture', 'description': 'claimed pass',
               'timestamp': '2026-12-07T00:00:00Z', 'artifact_metadata': metadata}
        preview = parse_evidence(project, 'json', json.dumps([row]))
        self.assertFalse(preview['errors'])
        self.assertNotIn('content_base64', preview['rows'][0]['artifact_metadata'])
        project['_evidence'] = [{'id': 'batch', 'timestamp': row['timestamp'], 'version': 3, 'rows': preview['rows']}]
        result = evidence_report(project, {})['rows'][0]
        self.assertEqual(result['verification_state'], 'integrity_verified')
        project['_evidence'][0]['rows'].append({**preview['rows'][0], 'status': 'fail'})
        self.assertEqual(evidence_report(project, {})['coverage'][0]['coverage'], 'conflicting')
        project['version'] += 1
        self.assertEqual(evidence_report(project, {})['rows'][0]['status'], 'unverified')
        metadata['sha256'] = '0' * 64
        self.assertIn('digest mismatch', parse_evidence(project, 'json', json.dumps([row]))['errors'][0])
        metadata['method'] = 'workbench-result-v1'
        bound = {key: metadata[key] for key in ('test_id', 'revision', 'producer', 'scope')}
        for requirements in (['R2'], ['R1']):
            raw = json.dumps({**bound, 'status': 'pass', 'requirement_ids': requirements}).encode()
            metadata.update(sha256=hashlib.sha256(raw).hexdigest(), content_base64=base64.b64encode(raw).decode())
            tested = parse_evidence(project, 'json', json.dumps([row]))
            if requirements == ['R2']:
                self.assertIn('does not match', tested['errors'][0])
            else:
                self.assertTrue(tested['rows'][0]['artifact_metadata']['binding_checked'])
