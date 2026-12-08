import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from atlas.validation import imported_tool_report
from atlas.vault import Vault
from atlas.vault_cli import _install_spec, _zip_source


class VaultReviewTests(unittest.TestCase):
    def test_safe_archive_reads_only_pinned_member(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / 'docs.zip'
            content=b'# Public doc\n\nThis fixture contains searchable text.'
            with zipfile.ZipFile(archive, 'w') as bundle:
                bundle.writestr('docs/page.md', content)
            descriptor = {'path': 'docs.zip', 'member': 'docs/page.md',
                          'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
            self.assertEqual(_zip_source(folder, descriptor), content)
            for override in ({'member': '../page.md'}, {'member': 'docs/missing.md'}, {'sha256': '0' * 64}):
                with self.assertRaises(ValueError):
                    _zip_source(folder, {**descriptor, **override})

            manifest = {'id': 'guide', 'title': 'Public doc', 'format': 'markdown', 'visibility': 'public',
                        'language': 'en', 'domain': 'test', 'version': '1', 'license': 'MIT', 'attribution': 'Fixture',
                        'verified_on': '2026-12-07', 'sha256': hashlib.sha256(content).hexdigest(),
                        'permissions': {'acquire': True, 'index': True, 'derive': True, 'redistribute': True}}
            vault=Vault(Path(folder) / 'vault.sqlite3')
            spec={'pack': 'zip-test', 'version': '1', 'sources': [{'manifest': manifest, 'archive': descriptor}]}
            pin=_install_spec(vault, spec, folder, False)
            self.assertEqual(vault.read('guide', pin)['original'], content)
            invalid={**spec, 'version': '2', 'sources': [{'manifest': {**manifest, 'sha256': '0' * 64}, 'archive': descriptor}]}
            with self.assertRaises(ValueError):
                _install_spec(vault, invalid, folder, False)
            self.assertEqual(vault.snapshot(pack='zip-test')['id'], pin)

    def test_language_report_adapters(self):
        ruff = {'kind': 'ruff-json', 'tool_version': '0.11.0', 'text': '[]'}
        self.assertEqual(imported_tool_report(ruff)['status'], 'pass')
        self.assertEqual(imported_tool_report({**ruff, 'tool_version': ''})['status'], 'unknown')
        eslint = {'kind': 'eslint-json', 'tool_version': '9.0.0',
                  'text': json.dumps([{'messages': [{'severity': 2}]}])}
        self.assertEqual(imported_tool_report(eslint)['errors'], 1)
        clippy = {'kind': 'clippy-cargo-json', 'tool_version': '1.85.0', 'text': '{"reason":"build-finished","success":true}'}
        self.assertEqual(imported_tool_report(clippy)['status'], 'pass')
        self.assertEqual(imported_tool_report({**clippy, 'text': '{}'})['status'], 'unknown')
