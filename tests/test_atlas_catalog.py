from copy import deepcopy
from importlib.util import find_spec
import unittest
from unittest.mock import patch
from atlas.catalog import digest, load_catalog, validate_catalog, neighbors, review_update, runtime_compatibility, strict_json
from atlas.pypi_source import fetch_release, stage_pypi


class CatalogTests(unittest.TestCase):
    def test_pypi_adapter_rejects_redirect_without_following_it(self):
        with patch('atlas.pypi_source.HTTPSConnection') as connect:
            connection=connect.return_value
            connection.getresponse.return_value.status=302
            with self.assertRaisesRegex(ValueError,'HTTP 302'):
                fetch_release('pytest','8.3.5')
            connect.assert_called_once_with('pypi.org',timeout=10)
            connection.request.assert_called_once()
            connection.close.assert_called_once()

    @unittest.skipUnless(find_spec('packaging'),'Optional packaging is not installed')
    def test_pinned_declarations_do_not_overstate_runtime_compatibility(self):
        catalog=load_catalog()
        def result(release,version):
            return runtime_compatibility(catalog,'django','cpython',release=release,python_version=version)
        self.assertEqual('incompatible',result('5.2.1','3.9')['version_status'])
        self.assertEqual('declared-match',result('5.2.1','3.13')['version_status'])
        self.assertEqual('unknown',result('999.9','3.13')['version_status'])

    def test_pypi_stage_leaves_pinned_snapshot_unchanged(self):
        baseline=load_catalog()
        fingerprint=digest(baseline)
        with patch('atlas.pypi_source.fetch_release',return_value=(
            b'{"info":{"name":"pytest","version":"8.3.5","requires_python":">=3.8",'
            b'"description":"CONTENT-MUST-STAY-OUT"}}'
        )):
            staged=stage_pypi(baseline,'pytest','8.3.5')
        self.assertEqual(['pytest'],staged['review']['changes']['records']['modified'])
        self.assertNotIn('CONTENT-MUST-STAY-OUT',str(staged))
        with patch('atlas.pypi_source.fetch_release',side_effect=OSError('Offline')):
            with self.assertRaises(OSError):
                stage_pypi(baseline,'pytest','8.3.5')
        self.assertEqual(fingerprint,digest(baseline))

    def test_expanded_catalog_has_language_and_runtime_coverage(self):
        catalog=load_catalog()
        records={row['id']:row for row in catalog['records']}
        languages=[row for row in records.values() if row['kind']=='language']
        self.assertGreaterEqual(len(languages),30)
        for language in languages:
            self.assertTrue({'typing','runtime','purpose','safety','platform','deployment'}
                            <= language['profile'].keys())
        links=[row for row in catalog['relationships'] if row['type']=='requires'
               and records[row['from']]['kind'] in {'framework','tool'}
               and records[row['to']]['kind']=='runtime']
        self.assertGreaterEqual(len({row['from'] for row in links}),50)
        self.assertGreaterEqual(sum(row['kind']=='storage' for row in records.values()),20)
        self.assertEqual('runtime-linked',runtime_compatibility(catalog,'pytest','cpython')['status'])
        self.assertEqual('unknown',runtime_compatibility(catalog,'pytest','nodejs')['status'])

    def test_conflicting_claims_preserve_both_sources(self):
        baseline=load_catalog()
        proposed=deepcopy(baseline)
        proposed['version']='review-fixture'
        sources=proposed['sources']
        sources[0]['snapshot_sha256']='a'*64
        record=proposed['records'][0]
        record['claims'].extend([
            {'text':'Supports the fixture finding.', 'sources':[sources[0]['id']],
             'finding_id':'sample-finding','stance':'supports'},
            {'text':'Opposes the fixture finding.', 'sources':[sources[1]['id']],
             'finding_id':'sample-finding','stance':'opposes'},
        ])
        rows=review_update(baseline,proposed)['claim_conflicts']
        self.assertEqual('sample-finding',rows[0]['finding_id'])
        self.assertEqual([('supports',[sources[0]['id']]),('opposes',[sources[1]['id']])],
                         [(claim['stance'],claim['source_ids']) for claim in rows[0]['claims']])
        self.assertNotIn('text',rows[0]['claims'][0])
        del record['claims'][-1]['stance']
        with self.assertRaisesRegex(ValueError,'invalid finding ID or stance'):
            validate_catalog(proposed)

    def test_catalog_graph_and_staged_review(self):
        current=load_catalog()
        self.assertTrue(any(edge['to']=='standard-asvs'
                            for edge in neighbors(current,'control-access')))
        proposed=deepcopy(current)
        proposed['version']='next'
        original_revision=current['records'][0]['revision']
        proposed['records'][0]['revision']+=1
        self.assertEqual([current['records'][0]['id']],review_update(current,proposed)['changes']['records']['modified'])
        self.assertEqual(original_revision,current['records'][0]['revision'])

    def test_rejects_missing_sources_duplicate_ids_and_redistribution(self):
        for change in (
            lambda catalog: catalog['records'].append(catalog['records'][0]),
            lambda catalog: catalog['records'][0]['claims'][0].update(sources=['missing-source']),
            lambda catalog: catalog['sources'][0].update(content='copied source text'),
        ):
            catalog=load_catalog()
            change(catalog)
            with self.assertRaises(ValueError):
                validate_catalog(catalog)
        with self.assertRaises(ValueError):
            strict_json('{"key":1,"key":2}')
