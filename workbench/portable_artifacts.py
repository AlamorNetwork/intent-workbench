"""Verify explicitly supplied sidecars without importing approvals or results."""

import json

from .contracts import portable_contract
from .portable_schema import VERSION, fingerprint


def portable_snapshot(project):
    authored=portable_contract(project,version=VERSION)
    authored.pop('artifacts',None)
    return fingerprint(authored)


def artifact_states(project):
    current=portable_snapshot(project)
    stored=project.get('_portable_artifacts',{})
    return [{
        'id':ref['id'],'kind':ref['kind'],
        'state':('unverified' if stored[ref['id']]['snapshot']==current and
                 stored[ref['id']]['sha256']==ref['sha256'] else 'stale')
        if ref['id'] in stored else 'missing',
    } for ref in project.get('artifacts',[])]


def preview_artifact(project, data):
    if not isinstance(data,dict):
        raise ValueError('Expected sidecar options')
    ref=next((ref for ref in project.get('artifacts',[]) if ref['id']==data.get('id')),None)
    if ref is None:
        raise ValueError('Unknown declared artifact')
    content=data.get('content')
    if not isinstance(content,(dict,list)):
        raise ValueError('/content: expected a JSON document')
    encoded=json.dumps(content,ensure_ascii=True,allow_nan=False).encode('ascii')
    if len(encoded)>1024*1024:
        raise ValueError('/content: sidecar exceeds 1 MiB')
    content_hash=fingerprint(content)
    current=portable_snapshot(project)
    if content_hash!=ref['sha256']:
        raise ValueError('/content: sidecar checksum mismatch')
    if ref.get('snapshot_sha256',current)!=current:
        raise ValueError('/snapshot_sha256: sidecar targets a different contract')
    return {'id':ref['id'],'sha256':content_hash,'snapshot':current,'state':'unverified',
            'digest':fingerprint([project['id'],project['version'],ref,current,content_hash])}
