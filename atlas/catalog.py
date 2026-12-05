"""Validation and traversal of versioned, portable Atlas knowledge."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

SCHEMA = '1.0'
BUILTIN = Path(__file__).with_name('knowledge.json')
KINDS = {'language','runtime','framework','tool','architecture','structure','frontend',
         'backend','storage','protocol','standard','control','privacy','quality',
         'benchmark','operations','test','policy'}
EDGES = {'supports','requires','conflicts_with','supersedes','applicable_to','verified_by'}
LAYERS = ('architecture','frontend','backend','storage','protocol')
CLASSES = {'desktop','mobile','web','cli','embedded','library','data-ai','distributed','hybrid'}
CRITERIA = ('quality','security','simplicity','cost','maintenance','performance')


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def strict_json(text):
    def pairs(entries):
        result = {}
        for key,value in entries:
            if key in result:
                raise ValueError(f'Duplicate JSON key: {key}')
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f'Non-finite JSON value: {value}')

    return json.loads(text,object_pairs_hook=pairs,parse_constant=invalid)


def load_json(path,limit=2*1024*1024):
    with Path(path).open('rb') as stream:
        content = stream.read(limit+1)
    if len(content)>limit:
        raise ValueError('JSON input exceeds its size limit')
    return strict_json(content.decode('utf-8-sig'))


def require(condition,message):
    if not condition:
        raise ValueError(message)


def strings(value):
    return isinstance(value,list) and all(isinstance(x,str) and x.strip() for x in value)


def index_records(items,prefix):
    require(isinstance(items,list) and len(items)<=1000,f'Expected a bounded {prefix} array')
    index = {}
    for item in items:
        require(isinstance(item,dict),f'Invalid {prefix} record')
        ident = item.get('id')
        require(isinstance(ident,str) and re.fullmatch(r'[a-z][a-z0-9-]{1,79}',ident),f'Invalid {prefix} ID')
        require(ident not in index,f'Duplicate {prefix} ID: {ident}')
        index[ident] = item
    return index


def validate_catalog(catalog):
    require(isinstance(catalog,dict) and catalog.get('schema_version')==SCHEMA,'Unsupported catalog schema')
    require(isinstance(catalog.get('version'),str) and catalog['version'].strip(),'Catalog version is required')
    sources = index_records(catalog.get('sources'),'source')
    records = index_records(catalog.get('records'),'knowledge')
    for key,source in sources.items():
        for field in ('title','authority','version','license','retrieval','url'):
            require(isinstance(source.get(field),str) and source[field].strip(),f'{key}: missing {field}')
        url = urlsplit(source['url'])
        require(url.scheme=='https' and url.hostname and not url.username and not url.password and
                not url.query and not url.fragment,f'{key}: expected public HTTPS source metadata')
        require(source['retrieval'] in ('verified','unverified','unavailable'),f'{key}: unknown retrieval state')
        require(source.get('role') in ('normative','advisory','reference'),f'{key}: unknown source role')
        if source['retrieval']=='verified':
            date.fromisoformat(source.get('verified_on',''))
        require(source.get('redistributable') is False and 'content' not in source,
                f'{key}: external source content must not be redistributed')
    for key,record in records.items():
        require(record.get('kind') in KINDS and type(record.get('revision')) is int and record['revision']>=1,
                f'{key}: invalid kind or revision')
        for field in ('title','license','lifecycle','confidence'):
            require(isinstance(record.get(field),str) and record[field].strip(),f'{key}: missing {field}')
        require(isinstance(record.get('applicability'),dict) and strings(record.get('limitations')),
                f'{key}: applicability and limitations are required')
        claims=record.get('claims')
        require(isinstance(claims,list) and claims,f'{key}: claims are required')
        for claim in claims:
            require(isinstance(claim,dict) and isinstance(claim.get('text'),str) and claim['text'].strip()
                    and strings(claim.get('sources')),f'{key}: malformed claim')
            require(all(source in sources for source in claim['sources']),f'{key}: unknown evidence source')
        if 'candidate' in record:
            option=record['candidate']
            require(isinstance(option,dict) and option.get('layer') in LAYERS and
                    isinstance(option.get('when'),dict) and isinstance(option.get('traits'),dict) and
                    strings(option.get('provides')),f'{key}: malformed candidate')
            require(all(type(value) is bool for value in option['when'].values()),f'{key}: condition must be boolean')
            scores=option.get('scores')
            require(isinstance(scores,dict) and set(scores)<=set(CRITERIA) and all(
                type(value) is int and 0<=value<=100 for value in scores.values()),f'{key}: invalid criteria scores')
    edges=catalog.get('relationships')
    require(isinstance(edges,list) and len(edges)<=5000,'Expected a bounded relationship array')
    seen=set()
    for edge in edges:
        require(isinstance(edge,dict) and strings([edge.get(k) for k in ('from','to','type')]),'Invalid relationship')
        relation=edge['from'],edge['type'],edge['to']
        require(relation[0] in records and relation[2] in records and relation[1] in EDGES,'Invalid relationship target or type')
        require(relation not in seen,'Duplicate relationship')
        seen.add(relation)
    return catalog


def load_catalog(path=BUILTIN):
    return validate_catalog(load_json(path))


def search(catalog,query='',kind=None):
    require(kind is None or kind in KINDS,'Unknown catalog kind')
    needle=query.casefold()
    return [record for record in catalog['records'] if (kind is None or record['kind']==kind) and
            needle in ' '.join((record['id'],record['title'],record['kind'])).casefold()]


def neighbors(catalog,ident):
    require(any(record['id']==ident for record in catalog['records']),'Unknown knowledge record')
    return [edge for edge in catalog['relationships'] if ident in (edge['from'],edge['to'])]


def review_update(current,candidate):
    validate_catalog(current)
    validate_catalog(candidate)
    require(candidate['version']!=current['version'],'A staged update needs a new catalog version')
    groups={}
    for field in ('sources','records','relationships'):
        def key(item):
            return item.get('id') or ':'.join((item['from'],item['type'],item['to']))
        before={key(x):x for x in current[field]}
        after={key(x):x for x in candidate[field]}
        groups[field]={'added':sorted(after.keys()-before.keys()),'removed':sorted(before.keys()-after.keys()),
                       'modified':sorted(k for k in before.keys()&after.keys() if before[k]!=after[k])}
    return {'state':'proposed','current':digest(current),'candidate':digest(candidate),'changes':groups}
