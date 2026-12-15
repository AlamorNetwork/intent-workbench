import base64
import io
import json
import os
from copy import deepcopy
from urllib.error import HTTPError
import zipfile

from test_contract_workflows import EVIDENCE, FIXTURE, HTTPTestCase, IMAGE
from workbench.contracts import import_contract, import_preview, portable_contract
from workbench.portable_schema import VERSION, fingerprint, validate_authored


def authored_contract():
    return {
        **deepcopy(FIXTURE),'schema_version':VERSION,
        'decisions':[{'id':'DEC-001','title':'Compare storage choices','state':'proposed','requirement_ids':['REQ-001']}],
        'review_policy':{'focus':'Review the draft','weights':{'Traceability':80}},
        'handoff_preferences':{'profile':'claude','include_references':True},
        'context_policy':{'max_characters':5000,'exclude':['notes']},
        'engineering_profile':{'classes':['web'],'facts':{'web_ui':True},'constraints':[{
            'layer':'storage','dimension':'deployment','allow':['local'],'requirement_ids':['REQ-001']}],
                               'knowledge_packs':[{'id':'core','version':'1'}]},
        'artifacts':[{'id':'ART-001','kind':'engineering','version':'1','sha256':'a'*64,
                      'path':'engineering/CONTRACT.json'}],
        'capabilities':[{'id':'CAP-001','state':'unknown','description':'Offline cache'}],
        'questions':[{'id':'Q-001','text':'Which browser?','requirement_ids':['REQ-001']}],
        'trace_links':[{'id':'TR-001','from_type':'decisions','from_id':'DEC-001',
                        'to_type':'requirements','to_id':'REQ-001','relation':'supports'}],
        'extensions':{'example.notes':{'version':'1','required':False,'data':{'count':0,'flag':False}}},
    }


class Schema17Tests(HTTPTestCase):
    def create(self, payload):
        digest=self.request('/api/import/preview',payload)['digest']
        return self.request('/api/import',{'contract':payload,'digest':digest,'confirm':True})

    def test_extraction_kit_catalog_is_current_and_legacy_shape_is_preserved(self):
        legacy=self.request('/api/extraction-kit')
        kit=self.request('/api/extraction-kit?schema_version=1.7')
        self.assertEqual({'schema_version','template','available_skills','available_roles',
                          'instructions','important'},set(legacy))
        self.assertEqual('1.6',legacy['schema_version'])
        self.assertEqual(self.request(kit['schema_endpoint']),kit['schema'])
        self.assertEqual(self.request('/api/template?schema_version=1.7'),kit['template'])
        self.assertEqual(self.request('/api/example/1.7'),kit['example'])
        self.assertEqual({'skills':60,'roles':200},kit['bank_limits'])
        self.assertEqual('1.7.2',kit['kit_version'])
        for instruction in ('PROJECT_CONTEXT.json', '*_Intent.json', 'image_data', 'valid image count'):
            self.assertIn(instruction,kit['instructions'])
        self.assertEqual([],self.request('/api/import/preview',kit['example'])['errors'])
        sample=self.create(kit['example'])
        self.assertTrue(self.request('/api/projects/'+sample['id']+'/audit')['ready_for_approval'])
        new_skills={'context-integrity-review','offline-source-review'}
        self.assertTrue(new_skills.isdisjoint(skill['id'] for skill in legacy['available_skills']))
        catalog=self.request('/api/bank/catalog')
        self.assertEqual(catalog['skills'],kit['available_skills'])
        self.assertEqual(catalog['roles'],kit['available_roles'])
        self.assertGreater(len(kit['available_roles']),len(legacy['available_roles']))
        for key in ('skills','roles'):
            ids=[item['id'] for item in kit['available_'+key]]
            self.assertEqual(len(ids),len(set(ids)))
        features={row['id']:row for row in kit['available_capabilities']}
        self.assertIn('Real-model',features['CAP-079']['description'])
        self.assertIn('lexical',features['CAP-090']['description'])
        self.assertIn('cursor',kit['handoff_profiles'])
        self.assertEqual({'claude','codex','generic'},set(kit['authored_handoff_preferences']))
        for target in kit['handoff_profiles'].values():
            self.assertEqual({'unknown'},set(target['capabilities'].values()))
        contract={**kit['template'],'capabilities':kit['available_capabilities'],
                  'bank':{**kit['template']['bank'],'skills':kit['available_skills'],
                          'roles':kit['available_roles']}}
        self.assertEqual([],self.request('/api/import/preview',contract)['errors'])

    def test_blank_template_and_real_http_round_trip(self):
        blank=self.request('/api/template?schema_version=1.7')
        self.assertEqual('1.7',blank['schema_version'])
        self.assertEqual([],self.request('/api/import/preview',blank)['errors'])
        self.assertEqual('1.6',self.request('/api/template')['schema_version'])
        self.assertEqual('1.7',self.request('/api/extraction-kit?schema_version=1.7')['schema_version'])
        self.assertEqual('1.7',self.request('/api/schema/1.7')['properties']['schema_version']['const'])
        payload=authored_contract()
        payload['project']['goals']=['first line\ncontinued','second goal']
        self.assertEqual([],validate_authored(payload))
        with self.assertRaises(HTTPError):
            self.request('/api/import',payload)
        project=self.create(payload)
        self.assertEqual('draft',project['status'])
        base='/api/projects/'+project['id']
        saved=self.request(base+'/json')
        for key in ('decisions','review_policy','handoff_preferences','context_policy','engineering_profile',
                    'artifacts','capabilities','questions','trace_links','extensions'):
            self.assertEqual(payload[key],saved[key],key)
        self.assertEqual(payload['project']['goals'],saved['project']['goals'])
        self.assertEqual([],self.request('/api/import/preview',saved)['errors'])
        with zipfile.ZipFile(io.BytesIO(self.request(base+'/export?profile=codex'))) as archive:
            self.assertEqual(saved,json.loads(archive.read('PROJECT_CONTEXT.json')))
            self.assertEqual('1.7',json.loads(archive.read('HANDOFF_MANIFEST.json'))['schema_version'])

    def test_unknown_fields_bounds_trust_and_bad_links_never_create_project(self):
        cases=[
            ('/unknown',lambda doc: doc.update(unknown={})),
            ('/requirements/0/title',lambda doc: doc['requirements'][0].update(title='a'*301)),
            ('/context_policy/max_characters',lambda doc: doc['context_policy'].update(max_characters=True)),
            ('/requirements/1/id',lambda doc: doc['requirements'][1].update(id='REQ-001')),
            ('/decisions/0/state',lambda doc: doc['decisions'][0].update(state='accepted')),
            ('/journeys/0/status',lambda doc: doc['journeys'][0].update(status='pass')),
            ('/tasks/0/evidence',lambda doc: doc['tasks'][0].update(evidence='injected report')),
            ('/artifacts/0/path',lambda doc: doc['artifacts'][0].update(path='safe/../outside.json')),
            ('/trace_links/0/to_id',lambda doc: doc['trace_links'][0].update(to_id='missing')),
            ('/extensions/example.notes',lambda doc: doc['extensions']['example.notes'].update(required=True)),
            ('/extensions/example.notes/data/api_key',lambda doc: doc['extensions']['example.notes']['data'].update(api_key='secret-marker')),
            ('/extensions/example.notes/data',lambda doc: doc['extensions']['example.notes'].update(data={'note':'C:/Users/private/file'})),
            ('/extensions/example.notes/data',lambda doc: doc['extensions']['example.notes'].update(
                data={'note':'Example text with Bearer '+('x'*24)})),
        ]
        for path,modify in cases:
            with self.subTest(path=path):
                payload=authored_contract()
                modify(payload)
                self.assertTrue(any(error.startswith(path) for error in self.request('/api/import/preview',payload)['errors']))
        self.assertEqual([],self.request('/api/projects'))

    def test_update_explicit_clear_and_stale_digest_preserve_locked_fields(self):
        payload=authored_contract()
        payload['project']['summary']='a useful baseline'
        payload['requirements'][0].update(policy='locked',text='Keep this protected text')
        project=self.create(payload)
        base='/api/projects/'+project['id']
        evidence={'format':'json','text':json.dumps(EVIDENCE)}
        evidence_preview=self.request(base+'/evidence/preview',evidence)
        self.request(base+'/evidence/apply',{**evidence,'digest':evidence_preview['digest'],'confirm':True})
        previous_evidence=self.request(base+'/evidence')['rows']
        delta={'schema_version':VERSION,'project':{},'operations':[{'op':'clear','path':'/project/summary'}],
               'requirements':[{'id':'REQ-001','text':'Replace protected text'}]}
        route=base+'/import-update'
        preview=self.request(route+'/preview',{'contract':delta})
        self.assertEqual([],preview['errors'])
        self.assertTrue(any('locked' in warning for warning in preview['warnings']))
        changed={**delta,'project':{'summary':'tampered'}}
        with self.assertRaises(HTTPError):
            self.request(route,{'contract':changed,'confirm':True,'digest':preview['digest']})
        self.assertEqual('a useful baseline',self.request(base+'/json')['project']['summary'])
        self.request(route,{'contract':delta,'confirm':True,'digest':preview['digest']})
        actual=self.request(base+'/json')
        self.assertEqual('',actual['project']['summary'])
        self.assertEqual('Keep this protected text',actual['requirements'][0]['text'])
        self.assertEqual(payload['extensions'],actual['extensions'])
        self.assertEqual(previous_evidence,self.request(base+'/evidence')['rows'])
        self.assertEqual(2,len(self.request(base+'/history')))

    def test_legacy_migration_and_compatibility_confirmation(self):
        for suffix in range(7):
            payload={**deepcopy(FIXTURE),'schema_version':f'1.{suffix}'}
            actual=portable_contract(import_contract(payload),version=VERSION)
            self.assertEqual([],import_preview(actual)['errors'])
            self.assertEqual('REQ-001',actual['requirements'][0]['id'])
            self.assertEqual(actual,portable_contract(import_contract(actual)))
        payload=authored_contract()
        payload['references'][0]['image_data']='data:image/png;base64,'+base64.b64encode(IMAGE).decode()
        project=self.create(payload)
        path='/api/projects/'+project['id']+'/json?schema_version=1.6&include_images=1'
        with self.assertRaises(HTTPError):
            self.request(path)
        preview=self.request(path+'&preview=1')
        self.assertIn('/extensions',preview['losses'])
        compatible=self.request(path+'&confirm='+preview['digest'])
        self.assertEqual('1.6',compatible['schema_version'])
        self.assertTrue(compatible['references'][0]['image_data'].endswith(base64.b64encode(IMAGE).decode()))
        self.assertNotIn('extensions',compatible)

    def test_artifact_tampering_and_missing_pack_are_visible(self):
        payload=authored_contract()
        content={'synthetic_report':'keep aside'}
        payload['artifacts'][0]['sha256']=fingerprint(content)
        project=self.create(payload)
        base='/api/projects/'+project['id']
        path=base+'/portable-artifacts'
        self.assertEqual('missing',self.request(path)['artifacts'][0]['state'])
        with self.assertRaises(HTTPError):
            self.request(path+'/preview',{'id':'ART-001','content':{'changed':True}})
        options={'id':'ART-001','content':content}
        preview=self.request(path+'/preview',options)
        self.request(path+'/apply',{**options,'digest':preview['digest'],'confirm':True})
        self.assertEqual('unverified',self.request(path)['artifacts'][0]['state'])
        self.assertNotIn('synthetic_report',json.dumps(self.request(base+'/json')))
        report=self.request(base+'/engineering/preview',{})
        self.assertEqual('missing',report['contract']['knowledge']['requested_packs'][0]['status'])
        self.request(base,{'summary':'A new revision'},method='PUT')
        self.assertEqual('stale',self.request(path)['artifacts'][0]['state'])

    def test_browser_can_edit_and_export_schema_17(self):
        if os.getenv('IW_BROWSER_TEST')!='1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser acceptance')
        from playwright.sync_api import expect, sync_playwright
        self.create(authored_contract())
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None)
            page=browser.new_page(accept_downloads=True)
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto(self.origin)
            page.locator('#import-launch').press('Enter')
            for control, endpoint in (
                ('#template-v17','/api/template?schema_version=1.7'),
                ('#extraction-kit-v17','/api/extraction-kit?schema_version=1.7'),
                ('#example-v17','/api/example/1.7'),
                ('#schema-v17','/api/schema/1.7'),
            ):
                with page.expect_download() as downloaded:
                    page.locator(control).press('Enter')
                self.assertTrue(downloaded.value.suggested_filename.endswith('-1.7.json'))
                self.assertEqual(self.request(endpoint),json.loads(downloaded.value.path().read_bytes()))
            page.locator('#import-dialog').press('Escape')
            page.locator('[data-pid]').first.click()
            page.locator('[data-tab="review"]').click()
            page.locator('#portable-settings > summary').press('Enter')
            settings=page.locator('#portable-settings-json')
            options=json.loads(settings.input_value())
            options['context_policy']['max_characters']=12000
            settings.fill(json.dumps(options))
            page.locator('#portable-settings-save').press('Enter')
            expect(page.locator('#portable-settings-feedback')).to_contain_text('تنظیمات ثبت شد')
            with page.expect_download() as downloaded:
                page.locator('#json-export-v17').press('Enter')
            self.assertEqual('intent-project-1.7.json',downloaded.value.suggested_filename)
            data=json.loads(downloaded.value.path().read_bytes())
            self.assertEqual(12000,data['context_policy']['max_characters'])
            with page.expect_download() as downloaded:
                page.locator('#json-export-v16').press('Enter')
            self.assertEqual('intent-project-1.6.json',downloaded.value.suggested_filename)
            old=json.loads(downloaded.value.path().read_bytes())
            self.assertEqual('1.6',old['schema_version'])
            self.assertNotIn('context_policy',old)
            browser.close()
