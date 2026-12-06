from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from http.client import HTTPResponse
from importlib.util import find_spec
import json
import sqlite3
from types import SimpleNamespace
from threading import Thread
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from atlas.vault import Vault
from atlas.vault import fingerprint
from atlas.vault_acquire import acquire
from atlas.vault_bundle import export_bundle, import_bundle
from atlas.vault_cli import _install, execute, freshness
from atlas.vault_documents import normalize
from atlas.vault_search import resolve_citation, search_passages
from atlas.mcp import process
from atlas.vault_model import LocalModel, ModelUnavailable
from workbench.ai_provider import ask_provider


def source(ident='sample', text='A locally licensed fixture.', visibility='public'):
    return {
        'manifest':{'id':ident,'version':'1','title':'Example guides','license':'CC0-1.0',
                    'attribution':'Synthetic Atlas fixture','format':'markdown','language':'en',
                    'domain':'engineering','visibility':visibility,
                    'permissions':{'acquire':True,'index':True,'derive':True,'redistribute':True}},
        'original':text.encode(),
        'passages':[{'locator':'#intro','heading':'Intro','text':text}],
    }


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.vault=Vault(self.root/'atlas.db')

    def test_pins_preserve_sources_and_deduplicate_originals_offline(self):
        with patch('socket.create_connection',side_effect=AssertionError('unexpected network')):
            first=self.vault.install('core','1',[source(),source('copy')])
            self.assertEqual(1,self.vault.stats()['unique_blobs'])
            second=self.vault.install('core','2',[source(text='Updated original.')])
            self.assertNotEqual(first,second)
            saved=self.vault.read('sample',first)
            self.assertEqual(source()['original'],saved['original'])
            self.assertEqual(source()['passages'],saved['passages'])
            self.assertEqual(first,saved['snapshot'])
            self.vault.activate(first)
            self.assertEqual(first,self.vault.snapshot()['id'])

    def test_private_export_and_unknown_acquisition_fail_closed(self):
        private=self.vault.install('core','1',[source(visibility='private')])
        with self.assertRaisesRegex(ValueError,'redistribution'):
            export_bundle(self.vault,private)
        invalid=source()
        invalid['manifest']['license']='unknown'
        with self.assertRaisesRegex(ValueError,'permission'):
            self.vault.install('core','2',[invalid])
        self.assertEqual(private,self.vault.snapshot()['id'])

    def test_portable_signatures_integrity_and_atomic_install(self):
        first=self.vault.install('core','1',[source()])
        target=Vault(self.root/'transport.db')
        key=b'i'*32
        bundle=export_bundle(self.vault,first,key=key)
        with self.assertRaisesRegex(ValueError,'signature'):
            import_bundle(target,bundle,key=b'x'*32)
        self.assertEqual([],target.packs())
        actual=import_bundle(target,bundle,key=key)
        self.assertEqual({'snapshot':first,'authenticity':'trusted-key-verified'},actual)
        bundle['sources'][0]['passages'][0]['text']='Tampered'
        with self.assertRaisesRegex(ValueError,'checksum'):
            import_bundle(target,bundle,key=key)
        self.assertEqual(first,target.snapshot()['id'])
        with closing(sqlite3.connect(target.path)) as db, db:
            db.execute('UPDATE blobs SET content=?',(b'tampered',))
        with self.assertRaisesRegex(ValueError,'checksum'):
            target.read('sample',first)

    def test_dependencies_block_incompatible_updates_without_removing_pins(self):
        core=self.vault.install('core','1',[source()])
        with self.assertRaisesRegex(ValueError,'missing pack'):
            self.vault.install('python','1',[source()],dependencies={'missing':'2'})
        extra=self.vault.install('python','1',[source()],dependencies={'core':'1'})
        with self.assertRaisesRegex(ValueError,'requires core 1'):
            self.vault.install('core','2',[source()])
        with self.assertRaisesRegex(ValueError,'depends on'):
            self.vault.uninstall('core')
        self.vault.uninstall('python')
        self.assertEqual(core,self.vault.snapshot()['id'])
        self.assertEqual(extra,self.vault.read('sample',extra)['snapshot'])

    def test_normalization_locators(self):
        examples = {
            'markdown': (b'# SQLite\n\n```sql\nSELECT 1;\n```', 'SELECT 1;'),
            'html': (b'<h1>SQLite</h1><p>Queries</p><script>hidden</script>', 'Queries'),
            'xml': (b'<guide><section>Queries</section></guide>', 'Queries'),
            'json': (b'{"sections":[{"text":"Queries"}]}', 'Queries'),
            'docset': (b'{"sections":[{"text":"Queries"}]}', 'Queries'),
        }
        for fmt, (raw, expected) in examples.items():
            with self.subTest(format=fmt):
                manifest = dict(source()['manifest'], format=fmt)
                rows = normalize(manifest, raw)['passages']
                self.assertIn(expected, rows[0]['text'])
                self.assertTrue(rows[0]['locator'])
                self.assertNotIn('hidden', rows[0]['text'])

    @unittest.skipUnless(find_spec('pypdf'),'optional PDF parser is absent')
    def test_pdf_normalization_keeps_page_locator(self):
        instruction=b'BT /F1 12 Tf 25 100 Td (Offline PDF fixture) Tj ET'
        objects=[
            b'<< /Type /Catalog /Pages 2 0 R >>',
            b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] '
            b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
            b'<< /Length %d >>\nstream\n%s\nendstream' % (len(instruction),instruction),
        ]
        raw=bytearray(b'%PDF-1.4\n')
        offsets=[]
        for index,value in enumerate(objects,1):
            offsets.append(len(raw))
            raw.extend(b'%d 0 obj\n%s\nendobj\n' % (index,value))
        start=len(raw)
        raw.extend(b'xref\n0 6\n0000000000 65535 f \n')
        for offset in offsets:
            raw.extend(b'%010d 00000 n \n' % offset)
        raw.extend(b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % start)
        doc=normalize(dict(source()['manifest'],format='pdf'),bytes(raw))
        self.assertEqual('page:1',doc['passages'][0]['locator'])
        self.assertEqual('Offline PDF fixture',doc['passages'][0]['text'])

    def test_install_path_and_quarantine(self):
        inputs = self.root / 'input'
        inputs.mkdir()
        spec = inputs / 'manifest.json'
        document = {'manifest': dict(source()['manifest'], format='json'), 'path': '../outside.json'}
        (self.root / 'outside.json').write_text('{}')
        with patch('pathlib.Path.cwd', return_value=self.root):
            spec.write_text(json.dumps({'pack':'core','version':'1','sources':[document]}))
            with self.assertRaisesRegex(ValueError, 'inside'):
                _install(self.vault, spec, False)
            document['path'] = 'doc.json'
            spec.write_text(json.dumps({'pack':'core','version':'1','sources':[document]}))
            (inputs / 'doc.json').write_text('{"malformed":')
            with self.assertRaisesRegex(ValueError, 'quarantine'):
                _install(self.vault, spec, False)
            self.assertEqual([], self.vault.packs())
            self.assertEqual(1, len(list((self.root / 'atlas-quarantine').glob('*.json'))))
            (inputs / 'doc.json').write_text('{"sections":[{"text":"safe resolution"}]}')
            pin = _install(self.vault, spec, False)
        self.assertEqual(pin, self.vault.snapshot()['id'])

    def test_native_docset_uses_local_html_and_deduplicates_index_anchors(self):
        root=self.root/'Guide.docset'/'Contents'/'Resources'
        docs=root/'Documents'
        docs.mkdir(parents=True)
        (docs/'guide page.html').write_bytes(b'<h1>Offline guide</h1><pre>SELECT 1;</pre><script>hidden</script>')
        with closing(sqlite3.connect(root/'docSet.dsidx')) as db, db:
            db.execute('CREATE TABLE searchIndex (id INTEGER PRIMARY KEY,name TEXT,type TEXT,path TEXT)')
            db.executemany('INSERT INTO searchIndex(path) VALUES (?)',[
                ('guide%20page.html#one',),('guide%20page.html#two',)])
        spec=self.root/'manifest.json'
        manifest=dict(source()['manifest'],format='docset')
        spec.write_text(json.dumps({'pack':'core','version':'1','sources':[
            {'manifest':manifest,'path':'Guide.docset'}]}))
        with patch('pathlib.Path.cwd',return_value=self.root):
            pin=_install(self.vault,spec,False)
            self.assertEqual(1,len(self.vault.snapshot()['sources']))
            hit=search_passages(self.vault,'SELECT')['matches'][0]
            self.assertEqual('guide page.html#line:2',hit['citation']['locator'])
            self.assertIn('SELECT 1;',resolve_citation(self.vault,hit['citation'])['text'])
            self.assertNotIn('hidden',hit['text'])
            with closing(sqlite3.connect(root/'docSet.dsidx')) as db, db:
                db.execute('INSERT INTO searchIndex(path) VALUES (?)',('%2e%2e/private.html',))
            with self.assertRaisesRegex(ValueError,'local indexed'):
                _install(self.vault,spec,False)
        self.assertEqual(pin,self.vault.snapshot()['id'])

    def test_filtered_search_citations_budget_and_portable_import(self):
        first = source(text='transaction rollback ' * 20)
        first['manifest'].update(verified_on='2026-01-01', stale_after_days=7)
        other = source('other', text='transaction rollback')
        other['manifest']['language'] = 'de'
        self.vault.install('core','1',[first,other])
        target = Vault(self.root / 'destination.db')
        with patch('socket.create_connection', side_effect=AssertionError('unexpected network')):
            import_bundle(target, export_bundle(self.vault))
            result = search_passages(target,'transaction rollback',language='en',budget=100)
            self.assertEqual(1,len(result['matches']))
            self.assertEqual(100,len(result['matches'][0]['text']))
            self.assertEqual(first['passages'][0]['text'],
                             resolve_citation(target,result['matches'][0]['citation'])['text'])
            self.assertEqual([],search_passages(target,'unknown')['matches'])
        states = {row['id']:row['status'] for row in freshness(target.snapshot(), date(2026,1,20))['sources']}
        self.assertEqual({'sample':'stale','other':'unknown'},states)

    def test_acquisition_is_opt_in_resumes_and_reuses_pinned_bytes(self):
        content = b'SELECT 1;'
        sha = fingerprint(content)
        manifest = dict(source()['manifest'], url='https://www.sqlite.org/example.html', sha256=sha)
        (self.root / (sha + '.partial')).write_bytes(content[:3])
        response = Mock(spec=HTTPResponse, status=206)
        response.getheader.return_value = f'bytes 3-{len(content)-1}/{len(content)}'
        response.read.side_effect = [content[3:], b'']
        with patch('atlas.vault_acquire.HTTPSConnection') as transport:
            connection = transport.return_value
            connection.getresponse.return_value = response
            with self.assertRaisesRegex(ValueError, 'disabled'):
                acquire(manifest, self.root)
            denied={**manifest,'permissions':{**manifest['permissions'],'acquire':False}}
            with self.assertRaisesRegex(ValueError,'permission'):
                acquire(denied,self.root,online=True)
            with patch.dict('os.environ', {'ATLAS_AIR_GAPPED':'1'}):
                with self.assertRaisesRegex(ValueError, 'disabled'):
                    acquire(manifest, self.root, online=True)
            transport.assert_not_called()
            with patch.dict('os.environ', {'ATLAS_AIR_GAPPED':'0'}):
                self.assertEqual(content,acquire(manifest, self.root, online=True))
                self.assertEqual(content,acquire(manifest, self.root, online=True))
            self.assertEqual('bytes=3-',connection.request.call_args.kwargs['headers']['Range'])
            transport.assert_called_once()

    def test_starters_list_dependencies_filter_languages_and_require_opt_in(self):
        opts=SimpleNamespace(db='vault.db',vault_action='starters',language=None)
        with patch('pathlib.Path.cwd',return_value=self.root):
            starter_info=execute(opts)
            self.assertEqual({'core','security','language','framework','standards','extended'},
                             {item['family'] for item in starter_info})
            opts.language='python'
            python_packs={item['pack']:item for item in execute(opts)}
            self.assertEqual({'language-python','framework-fastapi'},set(python_packs))
            self.assertEqual(python_packs['language-python']['version'],
                             python_packs['framework-fastapi']['dependencies']['language-python'])
            self.assertFalse(python_packs['language-python']['portable'])
            opts.vault_action='install-starter'
            opts.pack='core'
            opts.online=False
            opts.media=None
            with self.assertRaisesRegex(ValueError,'Network acquisition is disabled'):
                execute(opts)
            media=self.root/'media'
            media.mkdir()
            opts.media='media'
            catalog=Path(__file__).resolve().parents[1]/'atlas'/'starter_packs.json'
            selected=next(pack for pack in json.loads(catalog.read_text()) if pack['pack']=='core')
            name=selected['sources'][0]['manifest']['sha256']
            (media/name).write_text('unexpected bytes')
            with patch('socket.create_connection',side_effect=AssertionError('unexpected network')):
                with self.assertRaisesRegex(ValueError,'quarantine'):
                    execute(opts)
            self.assertEqual([],Vault(self.root/'vault.db').packs())

    def test_incomplete_update_leaves_previous_pack_searchable(self):
        pin=self.vault.install('core','1',[source(text='transaction rollback')])
        content=b'SELECT 1;'
        manifest=dict(source()['manifest'],url='https://www.sqlite.org/example.html',sha256=fingerprint(content))
        spec=self.root/'next.json'
        spec.write_text(json.dumps({'pack':'core','version':'2','sources':[{'manifest':manifest}]}))
        response=Mock(spec=HTTPResponse,status=200)
        response.read.side_effect=[content[:3],b'']
        with patch('pathlib.Path.cwd',return_value=self.root), \
                patch('atlas.vault_acquire.HTTPSConnection') as transport, \
                patch.dict('os.environ',{'ATLAS_AIR_GAPPED':'0'}):
            transport.return_value.getresponse.return_value=response
            with self.assertRaisesRegex(ValueError,'incomplete'):
                _install(self.vault,spec,True)
            self.assertEqual(pin,search_passages(self.vault,'rollback')['snapshot'])
            self.assertEqual(content[:3],(self.root/'atlas-cache'/(fingerprint(content)+'.partial')).read_bytes())

    def test_local_model_only_uses_numeric_loopback_and_cites_pinned_passage(self):
        requests=[]

        class Fixture(BaseHTTPRequestHandler):
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append((self.path,payload))
                if self.path=='/v1/embeddings':
                    response={'data':[{'index':index,'embedding':[1,0] if 'error' not in value else [0,1]}
                                      for index,value in enumerate(payload['input'])]}
                else:
                    response={'choices':[{'message':{'content':'{"summary":"Review backups","citations":[0]}'}}]}
                body=json.dumps(response).encode()
                self.send_response(200)
                self.send_header('Content-Length',str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        pin=self.vault.install('core','1',[source(text='transaction rollback'),source('unrelated','error')])
        report={'intent':{'hash':'fixture'},'classification':['desktop']}
        with HTTPServer(('127.0.0.1',0),Fixture) as server:
            worker=Thread(target=server.serve_forever)
            worker.start()
            try:
                address=f'http://127.0.0.1:{server.server_port}'
                model=LocalModel(address,'fixture','1','CC0-1.0')
                with patch('socket.getaddrinfo',side_effect=AssertionError('unexpected DNS')), \
                        patch.dict('os.environ',{'ATLAS_AIR_GAPPED':'1'}):
                    result=search_passages(self.vault,'revert',model=model)
                    self.assertEqual('hybrid',result['mode'])
                    self.assertEqual('sample',result['matches'][0]['citation']['source_id'])
                    review=model.suggest(report,result)
                    self.assertEqual(pin,review['citations'][0]['snapshot'])
                    search_passages(self.vault,'revert',model=model)
                    with self.assertRaisesRegex(ValueError,'disabled'):
                        ask_provider('https://external.invalid/v1/chat/completions','',b'{}')
                self.assertEqual([1,2,1],[len(payload['input']) for path,payload in requests
                                           if path=='/v1/embeddings'])
                self.assertIn('transaction rollback',requests[2][1]['messages'][1]['content'])
            finally:
                server.shutdown()
                worker.join()
        with self.assertRaisesRegex(ValueError,'127.0.0.1'):
            LocalModel('http://localhost:9000','fixture','1','CC0-1.0')
        with self.assertRaisesRegex(ValueError,'127.0.0.1'):
            LocalModel('http://127.0.0.1:9000@external.invalid','fixture','1','CC0-1.0')
        with patch('atlas.vault_model._LoopbackConnection',side_effect=OSError):
            result=search_passages(self.vault,'rollback',model=model)
        self.assertEqual('lexical',result['mode'])
        self.assertEqual('unavailable',result['semantic_status'])
        self.assertEqual(2,self.vault.clear_embeddings())
        self.assertEqual(pin,resolve_citation(self.vault,review['citations'][0])['citation']['snapshot'])

    def test_optional_model_tool_reads_one_cited_passage_without_accepting_paths(self):
        self.vault.install('core','1',[source(text='transaction rollback')])
        report={'intent':{'hash':'fixture'},'classification':['desktop']}
        retrieval=search_passages(self.vault,'rollback',public_only=True)
        model=LocalModel('http://127.0.0.1:8000','fixture','1','CC0-1.0')
        request={'choices':[{'message':{'tool_calls':[{'id':'call_1','type':'function','function':{
            'name':'read_passage','arguments':'{"index":0}'}}]}}]}
        result={'choices':[{'message':{'content':'{"summary":"Keep backups","citations":[0]}'}}]}
        with patch.object(model,'_post',side_effect=[request,result]) as provider:
            review=model.suggest(report,retrieval,use_tools=True)
            self.assertEqual([retrieval['matches'][0]['citation']],review['citations'])
            first,second=[call.args[1] for call in provider.call_args_list]
            self.assertNotIn('transaction rollback',first['messages'][1]['content'])
            self.assertEqual('tool',second['messages'][-1]['role'])
            self.assertIn('transaction rollback',second['messages'][-1]['content'])
            self.assertEqual('none',second['tool_choice'])
        request['choices'][0]['message']['tool_calls'][0]['function']['arguments']='{"index":0,"path":"extra"}'
        with patch.object(model,'_post',return_value=request) as provider:
            with self.assertRaisesRegex(ModelUnavailable,'valid advisory'):
                model.suggest(report,retrieval,use_tools=True)
            provider.assert_called_once()

    def test_mcp_uses_read_only_public_tools(self):
        self.vault.install('core','1',[source(),source('restricted',visibility='private')])
        def call(name, arguments):
            return process({'jsonrpc':'2.0','id':1,'method':'tools/call',
                            'params':{'name':name,'arguments':arguments}},self.vault)['result']
        with patch('socket.create_connection',side_effect=AssertionError('unexpected transport')):
            result=call('atlas_vault_search',{'query':'fixture'})
            matches=json.loads(result['content'][0]['text'])['matches']
            self.assertEqual(['sample'],[row['citation']['source_id'] for row in matches])
            reference={key:value for key,value in matches[0]['citation'].items()
                       if key in {'snapshot','source_id','version','locator','source_sha256'}}
            result=call('atlas_vault_resolve',reference)
            self.assertEqual(source()['passages'][0]['text'],json.loads(result['content'][0]['text'])['text'])
            result=call('atlas_vault_integrity',{})
            self.assertEqual(1,json.loads(result['content'][0]['text'])['public_sources_checked'])
            self.assertTrue(call('atlas_vault_search',{'query':'fixture','path':'../other'})['isError'])
            self.assertTrue(call('execute',{'command':'noop'})['isError'])
