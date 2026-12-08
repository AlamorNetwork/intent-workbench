"""Local coverage and retrieval evaluation using resolved snapshot citations."""

from statistics import median
from time import perf_counter
import tracemalloc

from .catalog import BUILTIN, digest, load_json, require
from .vault_search import resolve_citation, search_passages


def coverage(vault):
    catalog = load_json(BUILTIN.name, workspace=BUILTIN.parent)
    starters = load_json('starter_packs.json', workspace=BUILTIN.parent)
    installed = {pack['pack']: pack for pack in vault.packs()} if vault else {}
    sources = {source['id']: source for source in catalog['sources']}
    rows = []
    for language in catalog['records']:
        if language['kind'] != 'language':
            continue
        ident = language['id']
        references = sorted({source for claim in language['claims'] for source in claim['sources']})
        related = [spec for spec in starters if ident in spec['languages']]
        local = []
        for spec in related:
            pin = installed.get(spec['pack'])
            if not pin:
                continue
            for source in pin['sources']:
                if source['domain'] == 'license' or not source['permissions']['index']:
                    continue
                document = vault.read(source['id'], pin['id'])
                local.append({'id': source['id'], 'version': source['version'], 'sha256': source['sha256'],
                              'license': source['license'], 'snapshot': pin['id'], 'bytes': len(document['original']),
                              'sections': len(document['passages']), 'url': source['url']})
        rows.append({'id': ident, 'name': language['title'],
                     'coverage': 'locally_searchable' if local else 'metadata_only' if references else 'profile_only',
                     'scope': 'selected sources' if local else 'no local documents',
                     'sources': [{key: sources[ref].get(key) for key in ('id', 'url', 'license', 'version')}
                                 for ref in references],
                     'starter_packs': [spec['pack'] for spec in related], 'local_sources': local})
    return {'version': catalog['version'], 'rows': sorted(rows, key=lambda row: row['id']),
            'storage': vault.stats() if vault and installed else None}


def evaluate_retrieval(vault, dataset, *, limit=5, model=None):
    cases = dataset.get('cases') if isinstance(dataset, dict) else None
    require(isinstance(cases, list) and 1 <= len(cases) <= 100 and isinstance(dataset.get('version'), str),
            'Expected versioned retrieval cases')
    require(type(limit) is int and 1 <= limit <= 30, 'Invalid evaluation limit')
    rows = []
    tracemalloc.start()
    try:
        for case in cases:
            require(isinstance(case, dict) and isinstance(case.get('pack'), str)
                    and isinstance(case.get('snapshot'), str) and isinstance(case.get('expected'), list),
                    'Every case needs a pinned snapshot and expected citations')
            expected = {(item['source_id'], item['locator']) for item in case['expected']}
            pin = vault.snapshot(case['snapshot'], pack=case['pack'])
            require(pin['pack'] == case['pack'], 'Case snapshot and pack disagree')
            for source, locator in expected:
                document = vault.read(source, pin['id'])
                require(any(passage['locator'] == locator for passage in document['passages']),
                        'Expected passage is not in the case snapshot')
            for label, adapter in [('lexical', None)] + ([('semantic', model), ('hybrid', model)] if model else []):
                start = perf_counter()
                result = search_passages(vault, case['query'], snapshot=pin['id'], limit=limit,
                                         model=adapter, public_only=True, ranking=label)
                elapsed = (perf_counter() - start) * 1000
                citations = [item['citation'] for item in result['matches']]
                pairs = [(item['source_id'], item['locator']) for item in citations]
                for reference in citations:
                    resolve_citation(vault, reference, public_only=True)
                hits = set(pairs) & expected
                rows.append({'id': case['id'], 'mode': result['mode'], 'requested_mode': label, 'snapshot': pin['id'],
                             'engine': result['engine'], 'semantic_status': result['semantic_status'],
                             'embedding_model': result.get('embedding_model'), 'semantic_reason': result.get('semantic_reason'),
                             'coverage': result['coverage'], 'latency_ms': round(elapsed, 3), 'citations': citations,
                             'context_characters': sum(len(item['text']) for item in result['matches']),
                             'recall': len(hits) / len(expected) if expected else None,
                             'precision': len(hits) / limit if expected else None,
                             'reciprocal_rank': next((1 / pos for pos, ref in enumerate(pairs, 1) if ref in expected), 0) if expected else None})
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {'dataset_version': dataset['version'], 'dataset_hash': digest(dataset), 'k': limit, 'rows': rows,
            'median_ms': median(row['latency_ms'] for row in rows), 'peak_python_bytes': peak, 'storage': vault.stats()}
