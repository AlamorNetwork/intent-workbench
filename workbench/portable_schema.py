"""Strict, local validation for authored Schema 1.7 contracts."""

import hashlib
import json
import math
import re
from functools import lru_cache
from urllib.parse import urlsplit

from atlas.engine import normalize_profile

from .settings import ROOT

LEGACY_VERSIONS=tuple(f'1.{index}' for index in range(7))
VERSION='1.7'
VERSIONS=(*LEGACY_VERSIONS,VERSION)
FIELDS=('decisions','review_policy','handoff_preferences','context_policy','engineering_profile',
        'artifacts','capabilities','questions','trace_links','extensions')
LIST_FIELDS=('goals','non_goals','constraints')
EXTENSION_REGISTRY={'workbench.annotations':('1',)}
PRIVATE_KEY=re.compile(r'^(?:apikey|apitoken|accesstoken|refreshtoken|authtoken|bearertoken|token|password|credential|secret|privatekey|providerconfig|authorization|baseurl|localpath|absolutepath)$')
LOCAL_PATH=re.compile(r'(?:[A-Za-z]:[\\/]|\\\\|/(?:Users|home|tmp|etc)/)')
PRIVATE_VALUE=re.compile(r'(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|\bBearer\s+[A-Za-z0-9._~-]{12,}|\bsk-[A-Za-z0-9_-]{20,})')


@lru_cache(maxsize=1)
def specification():
    return json.loads((ROOT/'workbench'/'portable-1.7.schema.json').read_text(encoding='utf-8'))


def _pointer(path, key):
    return path+'/'+str(key).replace('~','~0').replace('/','~1')


def _matches(value, name):
    return {
        'object':isinstance(value,dict),'array':isinstance(value,list),'string':isinstance(value,str),
        'boolean':type(value) is bool,'null':value is None,
        'integer':type(value) is int or (type(value) is float and value.is_integer()),
    }[name]


def _inspect(value, rule, path, issues):
    if len(issues)>=80:
        return
    if '$ref' in rule:
        rule=specification()['$defs'][rule['$ref'].removeprefix('#/$defs/')]
    if 'anyOf' in rule:
        for candidate in rule['anyOf']:
            trial=[]
            _inspect(value,candidate,path,trial)
            if not trial:
                return
        issues.append(f'{path or "/"}: invalid field type or limits')
        return
    kind=rule.get('type')
    if kind and not _matches(value,kind):
        issues.append(f'{path or "/"}: expected {kind}')
        return
    if ('enum' in rule and value not in rule['enum']) or ('const' in rule and value!=rule['const']):
        issues.append(f'{path or "/"}: unsupported value')
        return
    if isinstance(value,dict):
        if len(value)>rule.get('maxProperties',10**6):
            issues.append(f'{path or "/"}: too many fields')
            return
        props=rule.get('properties',{})
        for key in rule.get('required',[]):
            if key not in value:
                issues.append(f'{_pointer(path,key)}: required field')
        for key,item in value.items():
            locate=_pointer(path,key)
            if 'propertyNames' in rule:
                _inspect(key,rule['propertyNames'],locate,issues)
            child=props.get(key,rule.get('additionalProperties',True))
            if child is False:
                issues.append(f'{locate}: unknown field')
            elif isinstance(child,dict):
                _inspect(item,child,locate,issues)
            if len(issues)>=80:
                break
    elif isinstance(value,list):
        if len(value)>rule.get('maxItems',10**6):
            issues.append(f'{path}: too many records')
        elif len(value)<rule.get('minItems',0):
            issues.append(f'{path}: too few records')
        elif 'items' in rule:
            for index,item in enumerate(value):
                _inspect(item,rule['items'],_pointer(path,index),issues)
    elif isinstance(value,str):
        if len(value)>rule.get('maxLength',10**7):
            issues.append(f'{path}: text exceeds its limit')
        elif 'pattern' in rule and not re.search(rule['pattern'],value):
            issues.append(f'{path}: invalid format')
    elif kind=='integer' and not rule.get('minimum',value)<=value<=rule.get('maximum',value):
        issues.append(f'{path}: number outside its limit')


def _privacy(value, path, issues, depth=0):
    if depth>20:
        issues.append(f'{path}: JSON nesting exceeds the limit')
    elif isinstance(value,dict):
        for key,child in value.items():
            current=_pointer(path,key)
            if PRIVATE_KEY.fullmatch(re.sub(r'[^a-z]','',key.lower())):
                issues.append(f'{current}: private field is not portable')
            else:
                _privacy(child,current,issues,depth+1)
            if len(issues)>=80:
                break
    elif isinstance(value,list):
        for index,child in enumerate(value):
            _privacy(child,_pointer(path,index),issues,depth+1)
            if len(issues)>=80:
                break
    elif (isinstance(value,str) and not path.endswith('/image_data') and
          (LOCAL_PATH.match(value.lstrip()) or PRIVATE_VALUE.search(value))):
        issues.append(f'{path}: private value or machine-local path')
    elif type(value) is float and not math.isfinite(value):
        issues.append(f'{path}: expected a finite number')


def validate_authored(value, existing=None):
    issues=[]
    _inspect(value,specification(),'',issues)
    if issues:
        return issues
    _privacy(value,'',issues)
    if issues:
        return issues
    for key in LIST_FIELDS:
        raw=value['project'].get(key)
        if isinstance(raw,list) and sum(map(len,raw))+max(0,len(raw)-1)>30000:
            issues.append(f'/project/{key}: combined text exceeds its limit')
    for index,record in enumerate(value.get('references',[])):
        if record.get('url'):
            try:
                url=urlsplit(record['url'])
                sensitive=re.search(r'(?:^|&)(?:api[_-]?key|token|access[_-]?token|password)=',url.query,re.I)
                if url.scheme not in ('http','https') or not url.hostname or url.username is not None or sensitive:
                    issues.append(f'/references/{index}/url: expected a public HTTP(S) URL')
            except ValueError:
                issues.append(f'/references/{index}/url: invalid URL')
    for index,record in enumerate(value.get('artifacts',[])):
        if any(part in ('','.','..') for part in record['path'].split('/')):
            issues.append(f'/artifacts/{index}/path: expected a safe relative path')
    if value.get('operations') and existing is None:
        issues.append('/operations: changes apply only to an existing project')
    for name,entry in value.get('extensions',{}).items():
        if entry['required'] and entry['version'] not in EXTENSION_REGISTRY.get(name,()):
            issues.append(f'/extensions/{name}: unsupported required extension')
        try:
            data=json.dumps(entry['data'],ensure_ascii=False,allow_nan=False).encode('utf-8')
            if len(data)>32*1024:
                issues.append(f'/extensions/{name}/data: exceeds 32 KiB')
        except (ValueError,UnicodeError):
            issues.append(f'/extensions/{name}/data: expected portable JSON')
    ids={}
    for group in ('requirements','references','screens','journeys','tasks','decisions','questions',
                  'artifacts','trace_links','capabilities'):
        selected=set()
        for index,row in enumerate(value.get(group,[])):
            if row['id'] in selected:
                issues.append(f'/{group}/{index}/id: duplicate identifier')
            selected.add(row['id'])
        ids[group]=selected|{item['id'] for item in (existing or {}).get(group,[])}
    for group in ('decisions','questions'):
        for index,row in enumerate(value.get(group,[])):
            for ident in row.get('requirement_ids',[]):
                if ident not in ids['requirements']:
                    issues.append(f'/{group}/{index}/requirement_ids: unknown requirement')
    for index,row in enumerate(value.get('trace_links',[])):
        for end in ('from','to'):
            if row[end+'_id'] not in ids[row[end+'_type']]:
                issues.append(f'/trace_links/{index}/{end}_id: unknown linked ID')
    if 'engineering_profile' in value:
        try:
            normalize_profile(atlas_profile(value['engineering_profile']),dict.fromkeys(ids['requirements']))
        except ValueError as error:
            issues.append(f'/engineering_profile: {error}')
    return issues[:80]


def atlas_profile(profile):
    projected={key:value for key,value in profile.items() if key!='knowledge_packs'}
    if 'weights' in projected:
        projected['weights']={key:int(value) for key,value in projected['weights'].items()}
    return projected


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=True,sort_keys=True,
                                     separators=(',',':'),allow_nan=False).encode('ascii')).hexdigest()
