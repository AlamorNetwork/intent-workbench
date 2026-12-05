import unittest
from copy import deepcopy

from atlas.engine import build_engineering_contract, compare, decide, evaluate_evidence, handoff


INTENT={'schema_version':'1.6','project':{'title':'Example'},
        'requirements':[{'id':'REQ-001','text':'Stable requirement','acceptance':'Observe a result'}]}


class DecisionTests(unittest.TestCase):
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
