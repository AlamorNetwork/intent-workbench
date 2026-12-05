import json
import os
from unittest.mock import patch
from urllib.error import HTTPError

from workbench import ai_provider, ai_review
from test_contract_workflows import HTTPTestCase, EVIDENCE


class AISettingsTests(HTTPTestCase):
    def settings(self,key='memory-only-test-key'):
        return {'base_url':'http://127.0.0.1:9999/v1','model':'review-fixture','api_key':key}

    def test_workspace_configuration_and_isolated_connection_test(self):
        with patch.object(ai_provider, 'AI_SESSION_PROVIDER',None), patch.dict(os.environ,{
            'IW_AI_MODEL':'environment-model','IW_AI_API_KEY':'environment-fixture-key',
        }), patch.object(ai_provider, 'ask_provider',return_value={'ok':True}) as provider:
            self.assertEqual('environment',self.request('/api/ai-settings')['source'])
            config=self.settings()
            status=self.request('/api/ai-settings',config)
            self.assertEqual('session',status['source'])
            self.assertNotIn(config['api_key'],json.dumps(status))
            self.assertNotIn('api_key',status)
            provider.assert_not_called()
            self.assertEqual([],self.request('/api/projects'))
            with self.assertRaises(HTTPError):
                self.request('/api/ai-settings/test',{})
            provider.assert_not_called()
            test=self.request('/api/ai-settings/test',{'confirm':True})
            self.assertTrue(test['connected'])
            url,key,wire=provider.call_args.args
            self.assertEqual(config['api_key'],key)
            self.assertEqual(config['base_url']+'/chat/completions',url)
            self.assertEqual({'model':'review-fixture','messages':[{'role':'user','content':ai_provider.AI_TEST_REQUEST}]},
                             json.loads(wire))
            with self.assertRaises(HTTPError):
                self.request('/api/ai-settings',dict(config,base_url='https://user:pass@example.com/v1'))
            with self.assertRaises(HTTPError):
                self.request('/api/ai-settings',config,headers={'Sec-Fetch-Site':'cross-site'})
            unauthenticated=self.request('/api/ai-settings',self.settings(''))
            self.assertTrue(unauthenticated['enabled'])
            with self.assertRaises(HTTPError):
                self.request('/api/ai-settings',dict(self.settings(''),base_url='https://example.com/v1'))
            restored=self.request('/api/ai-settings/reset',{'confirm':True})
            self.assertEqual('environment-model',restored['model'])

    def test_review_preview_matches_outbound_body_and_rotation_requires_new_consent(self):
        base=self.import_project()
        audit={'ratings':{dim:{'score':80,'reason':'Fixture'} for dim in ai_review.REVIEW_DIMENSIONS},
               'findings':[],'limitations':[]}
        with patch.object(ai_provider, 'AI_SESSION_PROVIDER',None), patch.object(ai_provider, 'ask_provider',return_value=audit) as provider:
            self.request('/api/ai-settings',self.settings())
            evidence={'format':'json','text':json.dumps([dict(EVIDENCE[0],source='private evidence source')])}
            review=self.request(base+'/evidence/preview',evidence)
            self.request(base+'/evidence/apply',dict(evidence,confirm=True,digest=review['digest']))
            atlas=self.request(base+'/engineering/preview',{'profile':{}})
            self.request(base+'/engineering/save',{'profile':{},'digest':atlas['digest'],'confirm':True})
            self.request(base,{'notes':'private notes marker'},method='PUT')
            with self.assertRaises(HTTPError):
                self.request(base+'/ai-review/preview',{'include_engineering':True})
            self.request(base+'/engineering/save',self._latest_atlas_options(base))
            options={'redact':['notes'],'include_evidence':True,'include_engineering':True,'focus':'Check storage'}
            preview=self.request(base+'/ai-review/preview',options)
            self.assertEqual(['notes'],preview['redacted_fields'])
            text=json.loads(preview['request']['messages'][1]['content'][0]['text'])
            self.assertEqual('Check storage',text['review_context']['review_focus'])
            self.assertEqual(1,text['review_context']['reported_evidence_counts'][0]['pass'])
            self.assertIn('atlas_decisions',text['review_context'])
            self.assertNotIn('private evidence source',json.dumps(text))
            self.assertNotIn('private notes marker',json.dumps(text))
            provider.assert_not_called()
            self.request('/api/ai-settings',self.settings('rotated-test-key'))
            with self.assertRaises(HTTPError):
                self.request(base+'/ai-review',dict(options,digest=preview['digest'],consent=True))
            provider.assert_not_called()
            updated=self.request(base+'/ai-review/preview',options)
            self.request(base+'/ai-review',dict(options,digest=updated['digest'],consent=True))
            self.assertEqual(updated['request'],json.loads(provider.call_args.args[2]))
            self.assertEqual('rotated-test-key',provider.call_args.args[1])
            self.assertNotIn('rotated-test-key',json.dumps(self.request(base+'/json')))

    def _latest_atlas_options(self,base):
        preview=self.request(base+'/engineering/preview',{'profile':{}})
        return {'profile':{},'digest':preview['digest'],'confirm':True}
