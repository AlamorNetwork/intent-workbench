from copy import deepcopy
import unittest
from atlas.catalog import load_catalog, validate_catalog, neighbors, review_update, strict_json


class CatalogTests(unittest.TestCase):
    def test_catalog_graph_and_staged_review(self):
        current=load_catalog()
        self.assertTrue(any(edge['to']=='standard-asvs'
                            for edge in neighbors(current,'control-access')))
        proposed=deepcopy(current)
        proposed['version']='next'
        proposed['records'][0]['revision']+=1
        self.assertEqual([current['records'][0]['id']],review_update(current,proposed)['changes']['records']['modified'])
        self.assertEqual(1,current['records'][0]['revision'])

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
