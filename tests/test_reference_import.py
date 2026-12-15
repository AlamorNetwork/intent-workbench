import base64
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from test_contract_workflows import HTTPTestCase, IMAGE
from workbench import storage
from workbench.images import MAX_IMAGE_BYTES
from workbench.settings import MAX_BODY


def embedded(raw=IMAGE):
    return 'data:image/png;base64,' + base64.b64encode(raw).decode('ascii')


def contract(*references):
    return {'schema_version': '1.7', 'project': {'title': 'Reference import fixture'},
            'requirements': [{'id': 'REQ-001', 'title': 'Fixture'}],
            'references': list(references)}


class ReferenceImportTests(HTTPTestCase):
    def apply(self, payload, project=None):
        path = f'/api/projects/{project}/import-update' if project else '/api/import'
        preview = self.request(path+'/preview', {'contract': payload} if project else payload)
        self.assertEqual(preview['errors'], [])
        result = self.request(path, {'contract': payload, 'confirm': True, 'digest': preview['digest']})
        return preview['reference_import'], result

    def test_preview_commit_metadata_relationships_and_image_integrity(self):
        first = {'id': 'REF-FIRST', 'name': 'First', 'mode': 'strict', 'notes': 'Note',
                 'preserve': 'Layout', 'modify': 'Color', 'forbidden': 'Cropping',
                 'image_data': embedded(), 'related_requirements': ['REQ-001']}
        payload = contract(first, {'id': 'REF-SECOND', 'image_data': embedded()},
                           {'id': 'REF-URL', 'url': 'https://example.test/guide'},
                           {'id': 'REF-TEXT'}, {'id': 'REF-MISSING', 'image_status': 'attached'})
        payload['requirements'][0]['reference_ids'] = ['REF-SECOND']
        preview, created = self.apply(payload)
        self.assertEqual((1, 5, 2, 2, 0, 1, 2, 2*len(IMAGE)),
                         tuple(preview[key] for key in ('requirements_detected', 'references_detected',
                               'embedded_detected', 'valid_images', 'invalid_images', 'missing_assets',
                               'relationships', 'storage_bytes')))
        self.assertEqual(['valid', 'valid', 'url_only', 'no_image', 'missing'],
                         [row['image'] for row in preview['records']])
        self.assertEqual((5, 2), (created['import_result']['references_created'],
                                 created['import_result']['images_written']))
        path = '/api/projects/' + created['id']
        reopened = self.request(path)
        self.assertCountEqual(['REF-FIRST', 'REF-SECOND'], reopened['requirements'][0]['reference_ids'])
        for key in ('id', 'name', 'mode', 'notes', 'preserve', 'modify', 'forbidden', 'related_requirements'):
            self.assertEqual(first[key], reopened['references'][0][key])
        for row in reopened['references'][:2]:
            self.assertEqual(row['related_requirements'], ['REQ-001'])
            self.assertEqual(hashlib.sha256(IMAGE).digest(), hashlib.sha256(
                self.request(path+'/images/'+row['filename'])).digest())
        exported = self.request(path+'/json?schema_version=1.7&include_images=1')
        _, reimported = self.apply(exported)
        self.assertEqual([row['id'] for row in reopened['references']],
                         [row['id'] for row in reimported['references']])
        self.assertEqual(2, reimported['import_result']['images_written'])

    def test_rejects_bad_images_and_duplicate_ids_without_writing(self):
        invalid = [
            ('data:image/png;base64,Not+Valid!','invalid Base64'),
            ('data:image/bmp;base64,YQ==','format must be'),
            (embedded(b'ordinary bytes'),'declared format'),
            (embedded(b'\x89PNG\r\n\x1a\n'),'declared format'),
            ('data:image/png;base64,','empty'),
            (embedded(bytes(MAX_IMAGE_BYTES+1)),'8 MiB'),
        ]
        for data, reason in invalid:
            with self.subTest(reason=reason):
                payload = contract({'id': 'REF-BAD', 'image_data': data})
                preview = self.request('/api/import/preview', payload)
                self.assertEqual(preview['reference_import']['invalid_images'], 1)
                self.assertIn(reason, preview['reference_import']['records'][0]['reason'])
                self.assertIn('REF-BAD', preview['errors'][0])
                with self.assertRaises(HTTPError) as rejected:
                    self.request('/api/import', {'contract': payload, 'confirm':True})
                self.assertEqual(rejected.exception.code, 400)
        duplicate = contract({'id': 'REF-DUP'}, {'id': 'REF-DUP'})
        preview = self.request('/api/import/preview', duplicate)
        self.assertTrue(any('duplicate' in issue for issue in preview['errors']))
        self.assertEqual([], list(storage.DATA.iterdir()))

    def test_http_request_limit_before_import(self):
        with self.assertRaises(HTTPError) as rejected:
            self.request('/api/import/preview', b'{}', headers={'Content-Length':str(MAX_BODY+1)})
        self.assertEqual(400, rejected.exception.code)
        self.assertEqual([], self.request('/api/projects'))

    def test_decoded_combined_limit_is_reported_before_writes(self):
        payload = contract({'id':'REF-ONE','image_data':embedded()},
                           {'id':'REF-TWO','image_data':embedded()})
        with patch('workbench.images.MAX_EMBEDDED_BYTES', len(IMAGE)):
            preview = self.request('/api/import/preview',payload)
            self.assertEqual(1,preview['reference_import']['valid_images'])
            self.assertEqual(1,preview['reference_import']['invalid_images'])
            self.assertIn('combined 16 MiB',preview['errors'][0])
            with self.assertRaises(HTTPError):
                self.request('/api/import', {'contract':payload,'confirm':True})
        self.assertEqual([],list(storage.DATA.iterdir()))

    def test_update_preview_commit_and_save_failure_rollback(self):
        _, created = self.apply(contract({'id':'REF-KEEP', 'image_data':embedded()}))
        project = created['id']
        path = '/api/projects/' + project
        folder = storage.project_dir(project)
        old_project = (folder/'project.json').read_bytes()
        old_assets = set((folder/'uploads').iterdir())
        data = contract({'id':'REF-KEEP','notes':'Updated'},
                        {'id':'REF-NEW','image_data':embedded(),'related_requirements':['REQ-001']})
        preview = self.request(path+'/import-update/preview', {'contract':data})
        self.assertEqual(['update','create'], [row['action'] for row in preview['reference_import']['records']])
        self.assertEqual(['kept','valid'], [row['image'] for row in preview['reference_import']['records']])
        with patch.object(Path, 'replace', side_effect=OSError('synthetic save failure')):
            with self.assertRaises(HTTPError):
                self.request(path+'/import-update', {'contract':data,'confirm':True,'digest':preview['digest']})
        self.assertEqual(old_project,(folder/'project.json').read_bytes())
        self.assertEqual(old_assets,set((folder/'uploads').iterdir()))
        self.assertFalse((folder/'project.tmp').exists())
        _, updated = self.apply(data, project)
        result = updated['import_result']
        self.assertEqual((1,1,1), (result['references_created'],result['references_updated'],result['images_written']))
        self.assertEqual(2, len(self.request(path)['references']))

    def test_new_project_save_failure_removes_written_images(self):
        data = contract({'id':'REF-ONE','image_data':embedded()})
        preview = self.request('/api/import/preview',data)
        with patch.object(Path, 'replace', side_effect=OSError('synthetic save failure')):
            with self.assertRaises(HTTPError):
                self.request('/api/import', {'contract':data,'confirm':True,'digest':preview['digest']})
        self.assertEqual([],self.request('/api/projects'))
        self.assertEqual([],list(storage.DATA.glob('*/uploads/*')))
        self.assertEqual([],list(storage.DATA.glob('*/project.tmp')))

    def test_folder_requires_explicit_choice_between_named_intent_contracts(self):
        if os.getenv('IW_BROWSER_TEST') != '1':
            self.skipTest('Set IW_BROWSER_TEST=1 to run browser smoke tests')
        from playwright.sync_api import expect, sync_playwright

        with TemporaryDirectory() as scratch, sync_playwright() as pw:
            folder=Path(scratch)/'Delivery'
            folder.mkdir()
            (folder/'Backend_Intent.json').write_text(json.dumps(contract()),encoding='utf-8')
            (folder/'Frontend_Intent.json').write_text(json.dumps(contract(
                {'id':'REF-ONE','image_data':embedded()})),encoding='utf-8')
            with pw.chromium.launch(channel=os.getenv('IW_BROWSER_CHANNEL') or None) as browser:
                page=browser.new_page()
                page.goto(self.origin)
                page.click('#import-folder')
                page.locator('#folder-import-files').set_input_files(str(folder))
                expect(page.locator('#folder-import-apply')).to_be_disabled()
                expect(page.locator('#folder-import-contract option')).to_have_count(3)
                page.locator('#folder-import-contract').select_option('Frontend_Intent.json')
                expect(page.locator('#folder-import-preview')).to_contain_text('مرجع: 1')
                page.click('#folder-import-apply')
                expect(page.locator('#heading')).to_have_text('Reference import fixture')
                page.locator('[data-tab="references"]').click()
                expect(page.locator('.ref-card')).to_have_count(1)
                page.click('#import-launch')
                page.locator('#import-file').set_input_files({'name':'test.zip',
                    'mimeType':'application/zip','buffer':b'archive placeholder'})
                page.click('#do-import')
                expect(page.locator('#import-feedback')).to_contain_text('ابتدا ZIP را استخراج کنید')
