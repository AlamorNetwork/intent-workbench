import unittest

from workbench.audit import contract_audit
from workbench.conflicts import conflict_findings
from workbench.models import default_project


class ConflictTests(unittest.TestCase):
    def test_explicit_modes_keep_both_locations_and_stay_warnings(self):
        project=default_project('Synthetic contract')
        project['summary']='Test conflict reporting'
        project['constraints']='- بدون بک‌اند\nDark only\nMust work offline\nفقط دادهٔ موقت'
        project['requirements']=[
            {'id':'REQ-001','text':'بک‌اند الزامی است\nLight only',
             'acceptance':'Always online\nPersistent data required','category':'functional'},
        ]
        report=contract_audit(project)
        warnings={row['code']:row for row in report['issues'] if 'sources' in row}
        self.assertEqual({'BACKEND_SCOPE','THEME_SCOPE','AVAILABILITY_SCOPE','PERSISTENCE_SCOPE'},
                         warnings.keys())
        self.assertTrue(report['ready_for_approval'])
        self.assertTrue(all(row['severity']=='warning' for row in warnings.values()))
        self.assertEqual({'intent.constraints','REQ-001.acceptance'},
                         {row['location'] for row in warnings['AVAILABILITY_SCOPE']['sources']})

    def test_numeric_conflicts_compare_tightest_bounds_for_one_metric_and_unit(self):
        project={'constraints':'Latency >= 100 ms\nLatency >= ۲۰۰.۵ ms',
                 'requirements':[{'id':'REQ-001','acceptance':'Latency <= 200.4 ms\nCapacity >= 5 MB\n'
                                                             'Capacity <= 1 mb\nCapacity <= 1 GiB'}]}
        findings=conflict_findings(project)
        self.assertEqual(['NUMERIC_BOUND_CONFLICT'],[row['code'] for row in findings])
        self.assertEqual(['Latency >= 200.5 ms','Latency <= 200.4 ms'],
                         [row['clause'] for row in findings[0]['sources']])

    def test_example_uncertain_and_scoped_prose_are_not_assertions(self):
        project={'constraints':'Dark only\nExample: light only\nOffline required\n'
                               'Some clients may be always online\nNo backend\n'
                               'Backend required for optional sync'}
        self.assertEqual([],conflict_findings(project))


if __name__=='__main__':
    unittest.main()
