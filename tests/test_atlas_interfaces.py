import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

from atlas.engine import build_engineering_contract
from atlas.mcp import serve_stdio
from atlas.validation import evaluate_policies, validate_artifacts
from test_atlas_engine import INTENT
from test_contract_workflows import HTTPTestCase

PROFILE={'classes':['web'],'facts':{'ui':True,'web_ui':True,'custom_server':False,
         'public_api':False,'persistent_data':False},'bindings':{'architecture':['REQ-001']}}


class AtlasInterfaceTests(unittest.TestCase):
    def test_cli_and_read_only_mcp(self):
        with TemporaryDirectory() as directory:
            source=Path(directory)/'project.json'
            source.write_text(json.dumps(INTENT),'utf-8')
            args=[sys.executable,'-m','atlas','export',str(source)]
            response=subprocess.run(args,capture_output=True,text=True,check=True)
            self.assertEqual('draft',json.loads(response.stdout)['status'])
            self.assertTrue(subprocess.run(args+['--format','markdown'],capture_output=True,text=True,
                                           check=True).stdout.startswith('# Engineering contract'))
            source.write_text('invalid','utf-8')
            self.assertEqual(2,subprocess.run(args,capture_output=True).returncode)
        messages=[{'id':1,'method':'initialize'},{'id':2,'method':'tools/list'},
                  {'id':3,'method':'tools/call','params':{'name':'atlas_analyze','arguments':{'intent':INTENT,'profile':PROFILE}}},
                  {'id':4,'method':'tools/call','params':{'name':'atlas_search','arguments':{'path':'outside.json'}}}]
        incoming=io.BytesIO(''.join(json.dumps(dict(message,jsonrpc='2.0'))+'\n' for message in messages).encode())
        outgoing=io.BytesIO()
        serve_stdio(incoming,outgoing)
        rows=[json.loads(line) for line in outgoing.getvalue().splitlines()]
        self.assertEqual('2025-06-18',rows[0]['result']['protocolVersion'])
        self.assertEqual(3,len(rows[1]['result']['tools']))
        self.assertEqual(['web'],json.loads(rows[2]['result']['content'][0]['text'])['classification'])
        self.assertTrue(rows[3]['result']['isError'])

    def test_static_validation_does_not_execute_and_required_policy_is_not_waivable(self):
        contract=build_engineering_contract(INTENT,PROFILE)
        artifacts=[{'name':'safe.py','kind':'python','text':'raise SystemExit(12)','requirement_ids':['REQ-001']},
                   {'name':'bad.py','kind':'python','text':'def invalid','requirement_ids':[]},
                   {'name':'unknown.bin','kind':'binary','text':'', 'requirement_ids':[]}]
        self.assertEqual(['pass','fail','unknown'],[row['status'] for row in validate_artifacts(contract,artifacts)])
        self.assertFalse(evaluate_policies(contract,[])['ready'])
        with self.assertRaises(ValueError):
            evaluate_policies(contract,[],[{'control_id':'control-a11y','reason':'Skip','approved_by':'Fixture'}])


class AtlasWorkbenchTests(HTTPTestCase):
    def test_workbench_round_trip_and_stale_sidecar(self):
        base=self.import_project()
        intent=self.request(base+'/json')
        self.assertIsNone(self.request(base+'/engineering')['current'])
        report=self.request(base+'/engineering/preview',{'profile':PROFILE})
        self.assertEqual(intent,self.request(base+'/json'))
        self.assertIsNone(self.request(base+'/engineering')['current'])
        options={'profile':PROFILE,'digest':report['digest'],'confirm':True}
        saved=self.request(base+'/engineering/save',options)
        self.assertFalse(saved['stale'])
        reviewed=self.request(base+'/engineering/review',{'decision':'decision-architecture','state':'accepted',
                              'reason':'Reviewed fixture','digest':saved['digest'],'confirm':True})
        self.assertEqual('accepted',reviewed['contract']['decisions'][0]['status'])
        self.assertEqual(intent,self.request(base+'/json'))
        self.assertEqual(1,len(self.request(base+'/engineering')['previous']))
        self.assertFalse(self.request(base+'/engineering/validate',{})['policies']['ready'])
        with zipfile.ZipFile(io.BytesIO(self.request(base+'/export'))) as archive:
            self.assertEqual(intent,json.loads(archive.read('PROJECT_CONTEXT.json')))
            self.assertIn('engineering/CONTRACT.json',archive.namelist())
            handoff=json.loads(archive.read('engineering/HANDOFF.json'))
            self.assertEqual('decision-architecture',handoff['accepted_decisions'][0]['id'])
        self.request(base,{'summary':'Update intent'},method='PUT')
        self.assertTrue(self.request(base+'/engineering')['current']['stale'])
        with zipfile.ZipFile(io.BytesIO(self.request(base+'/export'))) as archive:
            self.assertNotIn('engineering/CONTRACT.json',archive.namelist())

    def test_catalog_search_is_local_and_bounded(self):
        catalog=self.request('/api/atlas/v1/catalog?q=SQLite')
        self.assertEqual(['storage-sqlite'],[row['id'] for row in catalog['records']])
