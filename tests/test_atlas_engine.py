import unittest
from copy import deepcopy

from atlas.engine import build_engineering_contract, compare, decide, evaluate_evidence, handoff
from atlas.benchmark import compare_measurements, measure_analysis
from atlas.catalog import load_catalog
from atlas.facts import propose_facts


INTENT={'schema_version':'1.6','project':{'title':'Example'},
        'requirements':[{'id':'REQ-001','text':'Stable requirement','acceptance':'Observe a result'}]}


CLASS_FIXTURES = (
    (
        'desktop',
        {'ui': True,
         'web_ui': False,
         'offline': True,
         'custom_server': False,
         'public_api': False,
         'persistent_data': True,
         'transactions': True,
         'remote_writes': False},
        {'storage': ['transactions']},
        ('architecture-local', 'frontend-native', 'backend-none', 'storage-sqlite', 'protocol-none'),
    ),
    (
        'mobile',
        {'ui': True,
         'web_ui': False,
         'offline': True,
         'custom_server': False,
         'public_api': False,
         'persistent_data': False,
         'cross_platform': True},
        {'frontend': ['cross-platform']},
        ('architecture-local', 'frontend-cross-platform', 'backend-none', 'storage-none', 'protocol-none'),
    ),
    (
        'web',
        {'ui': True,
         'web_ui': True,
         'custom_server': False,
         'public_api': False,
         'persistent_data': False},
        {},
        ('architecture-static', 'frontend-static', 'backend-none', 'storage-none', 'protocol-none'),
    ),
    (
        'cli',
        {'ui': False,
         'custom_server': False,
         'public_api': False,
         'persistent_data': False},
        {},
        ('architecture-small', 'frontend-none', 'backend-none', 'storage-none', 'protocol-none'),
    ),
    (
        'embedded',
        {'ui': False,
         'offline': True,
         'custom_server': False,
         'public_api': False,
         'persistent_data': True,
         'transactions': True,
         'remote_writes': False},
        {'storage': ['transactions']},
        ('architecture-small', 'frontend-none', 'backend-none', 'storage-sqlite', 'protocol-none'),
    ),
    (
        'library',
        {'ui': False,
         'custom_server': False,
         'public_api': False,
         'persistent_data': False},
        {},
        ('architecture-small', 'frontend-none', 'backend-none', 'storage-none', 'protocol-none'),
    ),
    (
        'data-ai',
        {'ui': False,
         'custom_server': True,
         'distributed': False,
         'public_api': False,
         'persistent_data': True,
         'remote_writes': True},
        {},
        ('architecture-monolith', 'frontend-none', 'backend-service', 'storage-postgres', 'protocol-none'),
    ),
    (
        'distributed',
        {'ui': False,
         'custom_server': True,
         'public_api': True,
         'distributed': True,
         'persistent_data': True,
         'high_availability': True,
         'remote_writes': True},
        {},
        ('architecture-distributed', 'frontend-none', 'backend-distributed', 'storage-postgres', 'protocol-http'),
    ),
    (
        'hybrid',
        {'ui': True,
         'web_ui': True,
         'custom_server': True,
         'distributed': False,
         'public_api': True,
         'http_contract': True},
        {'protocol': ['openapi-contract']},
        ('architecture-monolith', 'frontend-static', 'backend-service', None, 'protocol-openapi'),
    ),
)


class DecisionTests(unittest.TestCase):
    def test_project_classes_produce_expected_decisions_offline(self):
        pinned=load_catalog()
        for kind,facts,capabilities,selections in CLASS_FIXTURES:
            with self.subTest(kind=kind):
                profile={'classes':[kind],'facts':facts,'capabilities':capabilities,
                         'bindings':{'architecture':['REQ-001']}}
                report=build_engineering_contract(INTENT,profile,pinned)
                self.assertEqual([kind],report['classification'])
                self.assertEqual(selections,tuple(row['selected'] for row in report['decisions']))
                self.assertEqual(['decision-architecture'],report['traceability']['REQ-001'])
                self.assertEqual(report,build_engineering_contract(INTENT,profile,pinned))
                for row in report['decisions']:
                    for alternative in row['alternatives']:
                        if alternative['status']=='unknown':
                            self.assertIsNone(alternative['score'])
                            self.assertTrue(alternative['reasons'])

    def test_structure_guidance_for_static_offline_and_service_projects(self):
        examples=(
            ('web',{'ui':True,'web_ui':True,'public_api':False,'custom_server':False,'persistent_data':False},
             'structure-static'),
            ('desktop',{'offline':True,'public_api':False,'ui':True,'web_ui':False},
             'structure-local'),
            ('web',{'custom_server':True,'distributed':False,'public_api':True},
             'structure-server'),
        )
        for project_class,facts,structure in examples:
            with self.subTest(structure=structure):
                report=build_engineering_contract(INTENT,{'classes':[project_class],'facts':facts})
                self.assertEqual([structure],report['blueprint']['structure_ids'])

    def test_phrase_proposals_preserve_unknowns_and_conflicts(self):
        result=propose_facts('بدون بک‌اند\nBackend required\nMust work offline\nReview the budget')
        self.assertEqual({'offline':True},result['facts'])
        self.assertEqual([{'fact':'custom_server','true_at':[2],'false_at':[1]}],result['conflicts'])
        self.assertEqual([{'line':4,'text':'Review the budget'}],result['unresolved'])

    def test_phrase_proposals_surface_hard_conflicts_and_unpriced_budgets(self):
        result=propose_facts('Storage deployment must be embedded\n'
                             'Storage deployment must be client-server\nBudget <= 100 USD')
        self.assertEqual('deployment',result['hard_conflicts'][0]['dimension'])
        self.assertEqual('requires-cost-evidence',result['budgets'][0]['status'])
        report=build_engineering_contract(INTENT,{'facts':result['facts'],'constraints':result['constraints']})
        self.assertTrue(all(row['selected'] is None for row in report['decisions']))

    def test_benchmark_measures_only_comparable_workloads(self):
        baseline=measure_analysis(INTENT,{},load_catalog(),5)
        self.assertGreater(baseline['median'],0)
        self.assertTrue(compare_measurements(baseline,baseline)['comparable'])
        other=deepcopy(baseline)
        other['workload']['profile']='different'
        self.assertEqual({'comparable':False,'mismatches':['workload']},
                         compare_measurements(baseline,other))

    def test_security_and_operations_follow_project_facts(self):
        private_api=build_engineering_contract(INTENT,{
            'facts':{'custom_server':True,'public_api':True,'sensitive_data':True,'offline':False},
            'bindings':{'controls':['REQ-001']}})
        local=build_engineering_contract(INTENT,{
            'facts':{'custom_server':False,'public_api':False,'sensitive_data':False,'offline':True}})
        applicable=lambda rows:{row['id'] for row in rows if row['applicability']=='applicable'}
        self.assertIn('control-input',applicable(private_api['controls']))
        self.assertNotIn('control-input',applicable(local['controls']))
        self.assertIn('ops-offline-recovery',applicable(local['guidance']))
        self.assertNotIn('ops-offline-recovery',applicable(private_api['guidance']))
        flow=next(row for row in private_api['blueprint']['data_flows'] if 'jurisdiction' in row)
        self.assertEqual('unknown',flow['jurisdiction'])
        control=next(row for row in private_api['controls'] if row['id']=='control-input')
        self.assertTrue(control['source_versions'])
        self.assertEqual(['REQ-001'],control['requirement_ids'])
        self.assertTrue(control['mandatory'])

    def test_expanded_patterns_and_explicit_transport_requirements(self):
        examples=(
            ('layered','layered-boundaries','architecture-layered','structure-layered'),
            ('ports_adapters','ports-adapters','architecture-hexagonal','structure-ports'),
            ('event_driven','event-driven','architecture-events','structure-events'),
        )
        for fact,capability,architecture,structure in examples:
            with self.subTest(fact=fact):
                report=build_engineering_contract(INTENT,{
                    'facts':{'custom_server':True, fact:True, 'rpc_streaming':True,'public_api':True},
                    'capabilities':{'architecture':[capability],'protocol':['grpc-streaming']},
                })
                self.assertEqual(architecture,report['blueprint']['deployment'])
                self.assertEqual([structure],report['blueprint']['structure_ids'])
                self.assertEqual('gRPC',report['blueprint']['interfaces'][0]['transport'])
        blocked=build_engineering_contract(INTENT,{'facts':{'offline':True,'managed_functions':True}})
        self.assertTrue(blocked['conflicts'])
        self.assertTrue(all(item['selected'] is None for item in blocked['decisions']))

    def test_golden_classes(self):
        for kind in ('desktop','mobile','web','cli','embedded','library','data-ai','distributed','hybrid'):
            with self.subTest(kind=kind):
                self.assertEqual([kind],build_engineering_contract(INTENT,{'classes':[kind]})['classification'])
        report=build_engineering_contract(INTENT)
        self.assertEqual(['unknown'],report['classification'])
        self.assertTrue(all(row['selected'] is None for row in report['decisions']))

    def test_static_site_and_approval(self):
        profile={'classes':['web'],'facts':{'ui':True,'web_ui':True,'custom_server':False,
                  'public_api':False,'persistent_data':False},'existing':{'storage':'storage-postgres'},
                 'bindings':{'architecture':['REQ-001'],'controls':['REQ-001']}}
        report=build_engineering_contract(INTENT,profile)
        self.assertEqual(report,build_engineering_contract(INTENT,profile))
        selected={row['layer']:row['selected'] for row in report['decisions']}
        self.assertEqual('architecture-static',selected['architecture'])
        self.assertEqual('storage-none',selected['storage'])
        self.assertEqual('backend-none',selected['backend'])
        self.assertEqual('overengineering',report['risks'][0]['type'])
        self.assertEqual([],handoff(report)['accepted_decisions'])
        approved=decide(report,'decision-architecture','accepted','Requirements reviewed')
        self.assertEqual('accepted',handoff(approved)['accepted_decisions'][0]['status'])
        revised=deepcopy(INTENT)
        revised['requirements'][0]['text']='Changed'
        diff=compare(report,build_engineering_contract(revised,profile))
        self.assertEqual(['REQ-001'],diff['changed_requirements'])
        self.assertIn('decision-architecture',diff['impacted_items'])

    def test_hard_filter_precedes_ranking_and_missing_facts_stay_unknown(self):
        profile={'facts':{'persistent_data':True,'remote_writes':False},
                 'constraints':[{'layer':'storage','dimension':'deployment','allow':['client-server'],
                                 'requirement_ids':['REQ-001']}]}
        report=build_engineering_contract(INTENT,profile)
        storage=next(row for row in report['decisions'] if row['layer']=='storage')
        self.assertIsNone(storage['selected'])
        sqlite=next(row for row in storage['alternatives'] if row['id']=='storage-sqlite')
        self.assertEqual('rejected',sqlite['status'])
        self.assertIsNone(sqlite['score'])
        profile['constraints'].append({'layer':'storage','dimension':'deployment','allow':['embedded']})
        self.assertTrue(build_engineering_contract(INTENT,profile)['conflicts'])

    def test_service_offline_and_legacy_boundaries(self):
        service=build_engineering_contract(INTENT,{'classes':['web','distributed'],
            'facts':{'public_api':True,'custom_server':True,'distributed':True,'persistent_data':True,
                     'remote_writes':True,'sensitive_data':True,'multiuser':True,'high_availability':True},
            'capabilities':{'backend':['missing-control']}})
        self.assertEqual(['distributed','web'],service['classification'])
        self.assertTrue(any(row['type']=='underengineering' and row['layer']=='backend' for row in service['risks']))
        self.assertEqual('HTTP',service['blueprint']['interfaces'][0]['transport'])
        self.assertEqual(2,len(service['blueprint']['trust_boundaries']))
        offline=build_engineering_contract(INTENT,{'classes':['desktop'],'facts':{
            'offline':True,'public_api':False,'custom_server':False,'ui':True,'web_ui':False,
            'persistent_data':True,'transactions':True,'remote_writes':False},
            'capabilities':{'storage':['transactions']},'existing':{'frontend':'custom-ui'}})
        self.assertEqual('architecture-local',offline['decisions'][0]['selected'])
        self.assertEqual('storage-sqlite',next(row for row in offline['decisions'] if row['layer']=='storage')['selected'])
        frontend=next(row for row in offline['decisions'] if row['layer']=='frontend')
        self.assertEqual('unknown',next(row for row in frontend['alternatives'] if row['id']=='custom-ui')['status'])

    def test_evidence_requires_observation_and_preserves_failure(self):
        report=build_engineering_contract(INTENT,{'facts':{'web_ui':True},'bindings':{'controls':['REQ-001']}})
        claimed={'control_id':'control-a11y','status':'pass','source':'QA','timestamp':'2026-11-25T06:00:00Z',
                 'requirement_ids':['REQ-001']}
        def result(rows):
            return next(row for row in evaluate_evidence(report,rows) if row['control_id']=='control-a11y')['status']
        self.assertEqual('unknown',result([claimed]))
        observed=dict(claimed,observed=True,description='Keyboard path observed')
        self.assertEqual('pass',result([observed]))
        self.assertEqual('fail',result([observed,dict(observed,status='fail')]))
        with self.assertRaises(ValueError):
            result([dict(claimed,requirement_ids=['REQ-MISSING'])])
