"""Validation and traversal of versioned, portable Atlas knowledge."""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .yaml_input import load_yaml

SCHEMA = '1.0'
BUILTIN = Path(__file__).with_name('knowledge.json')
KINDS = {'language','runtime','framework','tool','architecture','structure','frontend',
         'backend','storage','protocol','standard','control','privacy','quality',
         'benchmark','operations','test','policy'}
EDGES = {'supports','requires','conflicts_with','supersedes','applicable_to','verified_by'}
LAYERS = ('architecture','frontend','backend','storage','protocol')
CLASSES = {'desktop','mobile','web','cli','embedded','library','data-ai','distributed','hybrid'}
CRITERIA = ('quality','security','simplicity','cost','maintenance','performance')
STANCES = ('supports', 'opposes')
REVIEW_SCOPES = {'public-standard-entry','published-specification','official-documentation',
                 'implementation-reference','registry-metadata'}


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


def workspace_file(path, *, workspace=None):
    """Resolve a data file under the caller's trusted working directory."""
    root=Path.cwd().resolve() if workspace is None else Path(workspace).resolve()
    candidate=(root / path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError('Atlas inputs must be inside the current working directory')
    return candidate


def load_json(path,limit=2*1024*1024, *, workspace=None):
    path=workspace_file(path,workspace=workspace)
    with path.open('rb') as stream:
        content = stream.read(limit+1)
    if len(content)>limit:
        raise ValueError('JSON input exceeds its size limit')
    text=content.decode('utf-8-sig')
    if path.suffix.casefold() not in {'.yaml','.yml'}:
        return strict_json(text)
    if text.lstrip().startswith(('{','[')):
        try:
            return strict_json(text)
        except json.JSONDecodeError:
            pass
    value=load_yaml(text)
    try:
        canonical(value)
    except (ValueError,TypeError) as error:
        raise ValueError('Use JSON-compatible YAML values; quote dates and version numbers') from error
    return value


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
        require(set(source) <= {'id','title','authority','version','license','retrieval','url',
                               'role','redistributable','verified_on','snapshot_sha256','review_scope'},
                f'{key}: source entries contain metadata only')
        if 'review_scope' in source:
            require(isinstance(source['review_scope'],str) and source['review_scope'] in REVIEW_SCOPES
                    and source['retrieval']=='verified',f'{key}: invalid verified source scope')
        if 'snapshot_sha256' in source:
            fingerprint = source['snapshot_sha256']
            require(isinstance(fingerprint,str) and re.fullmatch(r'[0-9a-f]{64}',fingerprint),
                    f'{key}: expected a SHA-256 snapshot fingerprint')
    for key,record in records.items():
        require(record.get('kind') in KINDS and type(record.get('revision')) is int and record['revision']>=1,
                f'{key}: invalid kind or revision')
        for field in ('title','license','lifecycle','confidence'):
            require(isinstance(record.get(field),str) and record[field].strip(),f'{key}: missing {field}')
        require(isinstance(record.get('applicability'),dict)
                and all(type(value) is bool for value in record['applicability'].values())
                and strings(record.get('limitations')),
                f'{key}: applicability and limitations are required')
        if record['kind']=='control':
            require(strings([record.get('verification')]), f'{key}: control verification is required')
        profile=record.get('profile',{})
        require(isinstance(profile,dict),f'{key}: expected a profile object')
        release_metadata=profile.get('release_metadata',{})
        require(isinstance(release_metadata,dict) and len(release_metadata)<=100,
                f'{key}: invalid release metadata')
        for release,entry in release_metadata.items():
            require(isinstance(release,str) and release and isinstance(entry,dict)
                    and isinstance(entry.get('source_id'),str)
                    and entry['source_id'] in sources
                    and sources[entry['source_id']].get('review_scope')=='registry-metadata'
                    and sources[entry['source_id']]['version']==release
                    and (entry.get('requires_python') is None or
                         isinstance(entry['requires_python'],str) and len(entry['requires_python'])<=200),
                    f'{key}: release metadata requires matching registry provenance')
        claims=record.get('claims')
        require(isinstance(claims,list) and claims,f'{key}: claims are required')
        for claim in claims:
            require(isinstance(claim,dict) and isinstance(claim.get('text'),str) and claim['text'].strip()
                    and strings(claim.get('sources')),f'{key}: malformed claim')
            require(all(source in sources for source in claim['sources']),f'{key}: unknown evidence source')
            if 'finding_id' in claim or 'stance' in claim:
                finding = claim.get('finding_id')
                require(isinstance(finding,str) and re.fullmatch(r'[a-z][a-z0-9-]{1,79}',finding)
                        and claim.get('stance') in STANCES,f'{key}: invalid finding ID or stance')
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


def load_catalog(path=None):
    if path is None:
        return validate_catalog(load_json(BUILTIN.name,workspace=BUILTIN.parent))
    return validate_catalog(load_json(path))


def search(catalog,query='',kind=None):
    require(kind is None or kind in KINDS,'Unknown catalog kind')
    needle=query.casefold()
    return [record for record in catalog['records'] if (kind is None or record['kind']==kind) and
            needle in ' '.join((record['id'],record['title'],record['kind'])).casefold()]


def neighbors(catalog,ident):
    require(any(record['id']==ident for record in catalog['records']),'Unknown knowledge record')
    return [edge for edge in catalog['relationships'] if ident in (edge['from'],edge['to'])]


def runtime_compatibility(catalog, component, runtime, *, release=None, python_version=None):
    records={row['id']:row for row in catalog['records']}
    require(component in records and records[component]['kind'] in {'framework','tool'},
            'Unknown framework or tool')
    require(runtime in records and records[runtime]['kind']=='runtime','Unknown runtime')
    relations={edge['type'] for edge in catalog['relationships']
               if edge['from']==component and edge['to']==runtime}
    status=('incompatible' if 'conflicts_with' in relations else
            'runtime-linked' if relations & {'requires','supports'} else 'unknown')
    profile=records[component].get('profile',{})
    result={'component':component,'runtime':runtime,'status':status,
            'supported_versions':profile.get('supported_versions','unknown')}
    if release is None and python_version is None:
        return result
    require(python_version is not None and release is not None and runtime=='cpython',
            'A pinned release and Python version are required for a CPython version check')
    version=profile.get('release_metadata',{}).get(release)
    if not version or not version.get('requires_python'):
        return {**result,'release':release,'python_version':python_version,'version_status':'unknown'}
    try:
        from packaging.specifiers import InvalidSpecifier, SpecifierSet
        from packaging.version import InvalidVersion, Version
    except ImportError as error:
        raise ValueError('Version checks require the optional packaging library') from error
    try:
        matches=Version(python_version) in SpecifierSet(version['requires_python'])
    except (InvalidVersion,InvalidSpecifier) as error:
        raise ValueError('Invalid Python version or release requirement') from error
    return {**result,'release':release,'python_version':python_version,
            'version_status':'declared-match' if matches else 'incompatible',
            'requires_python':version['requires_python'],'source_id':version['source_id']}


def claim_conflicts(catalog):
    """Keep both sides of declared disagreements for human review."""
    findings = {}
    for record in sorted(catalog['records'],key=lambda item:item['id']):
        for index, claim in enumerate(record['claims']):
            if 'finding_id' in claim:
                findings.setdefault(claim['finding_id'], []).append({
                    'record_id':record['id'], 'claim_index':index,
                    'stance':claim['stance'], 'source_ids':sorted(set(claim['sources'])),
                })
    return [{'finding_id':ident,'claims':claims} for ident,claims in sorted(findings.items())
            if {claim['stance'] for claim in claims} == set(STANCES)]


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
    return {'state':'proposed','current':digest(current),'candidate':digest(candidate),
            'changes':groups,'claim_conflicts':claim_conflicts(candidate)}
