import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from workbench import common, http_server, models, storage

class PathSecurityTests(unittest.TestCase):
    def test_reject_path_traversal_and_bad_project_ids(self):
        for bad in ('../outside', '/tmp/outside', 'a'*31 + '/', 'A'*32, 'x'*32, 'a'*32+'../'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                storage.project_dir(bad)

    def test_reject_unsafe_image_names(self):
        pid = 'a'*32
        for bad in ('../../config.json', '../secret.png', '/tmp/image.png',
                    'abc.png', 'b'*32+'.svg', 'b'*32+'.png/../../a'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                storage.upload_file(pid, bad)

    def test_existing_invalid_legacy_image_is_not_read(self):
        self.assertIsNone(storage.existing_upload('a'*32, '../secret.png'))

    def test_symlink_upload_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.object(storage, 'DATA', root/'data'):
                pid='a'*32
                (root/'data'/pid).mkdir(parents=True)
                (root/'outside').mkdir()
                (root/'data'/pid/'uploads').symlink_to(root/'outside', target_is_directory=True)
                with self.assertRaises(ValueError):
                    storage.upload_file(pid, 'b'*32+'.png')

    def test_project_symlink_escape(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'data').mkdir()
            (root/'outside').mkdir()
            (root/'data'/('a'*32)).symlink_to(root/'outside', target_is_directory=True)
            with patch.object(storage, 'DATA', root/'data'):
                with self.assertRaises(ValueError):
                    storage.project_dir('a'*32)

class HeaderSecurityTests(unittest.TestCase):
    def test_reject_header_injection(self):
        for payload in ('ok\r\nX-Evil: true', 'ok\nInjected:1', 'ok\rInjected:1', 'ok\x00bad'):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                common.safe_header_value(payload)

    def test_reject_untrusted_header_before_writing_response(self):
        handler = object.__new__(http_server.Handler)
        handler.wfile = io.BytesIO()
        with self.assertRaises(ValueError):
            handler.send(200, {'ok': True}, headers={'X-Example': 'yes\r\nX-Evil: 1'})
        self.assertEqual(handler.wfile.getvalue(), b'')

if __name__ == '__main__':
    unittest.main()

class AdditionalSecurityRegressionTests(unittest.TestCase):
    def test_reject_symlinked_project_json_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            pid='a'*32
            (root/'data'/pid).mkdir(parents=True)
            (root/'outside.json').write_text('{"secret":true}')
            (root/'data'/pid/'project.json').symlink_to(root/'outside.json')
            with patch.object(storage, 'DATA',root/'data'):
                with self.assertRaises(ValueError):
                    storage.read_project(pid)

    def test_normal_project_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'data').mkdir()
            with patch.object(storage, 'DATA',root/'data'):
                p=models.default_project('Demo')
                storage.save_project(p)
                result=storage.read_project(p['id'])
                self.assertEqual(result['title'],'Demo')

    def test_valid_file_name_is_kept_under_uploads(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'data').mkdir()
            with patch.object(storage, 'DATA',root/'data'):
                path=storage.upload_file('a'*32,'b'*32+'.png')
                self.assertEqual(path.parent.name,'uploads')
                self.assertEqual(path.name,'b'*32+'.png')

    def test_reject_non_string_header(self):
        for bad in (None, b'foo', 42):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                common.safe_header_value(bad)
