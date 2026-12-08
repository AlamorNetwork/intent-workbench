"""HTTP endpoints for engineering."""

import os
from urllib.parse import parse_qs, urlparse

from atlas.catalog import digest as atlas_digest
from atlas.catalog import load_catalog as atlas_load_catalog
from atlas.catalog import search as atlas_search
from atlas.engine import build_engineering_contract
from atlas.engine import decide as atlas_decide
from atlas.validation import evaluate_policies as atlas_policies
from atlas.validation import validate_artifacts as atlas_validate_artifacts
from atlas.vault import Vault
from atlas.vault_review import coverage
from atlas.vault_search import attach_evidence, search_passages

from ..atlas_adapter import atlas_current, store_atlas_contract
from ..change_review import drift_review
from ..contracts import portable_contract
from ..portable_schema import atlas_profile
from ..storage import (
    MUTATIONS,
    read_project,
    read_stored_project,
    save_project,
    stored_project_folder,
)

def get_catalog(request, _match):
    params=parse_qs(urlparse(request.path).query)
    catalog=atlas_load_catalog()
    return request.send(200,{'knowledge_version':catalog['version'],
                          'records':atlas_search(catalog,params.get('q',[''])[0][:500],params.get('kind',[None])[0]),
                          'sources':catalog['sources']})


def get_sidecar(request, engineering):
    project=read_project(engineering.group(1))
    current=atlas_current(project)
    return request.send(200,{'current':current,'previous':[
        {'hash':atlas_digest(row),'knowledge':row['knowledge'],'intent_hash':row['intent']['hash']}
        for row in reversed(project.get('_atlas_revisions',[]))
    ]})


def update_sidecar(request, engineering):
    data=request.json_body()
    if not isinstance(data,dict):
        raise ValueError('Expected engineering options')
    pid,operation=engineering.groups()
    with MUTATIONS:
        folder=stored_project_folder(pid)
        project=read_stored_project(folder)
        if operation in ('preview','save'):
            authored=project.get('engineering_profile',{})
            selected=data.get('profile')
            report=build_engineering_contract(portable_contract(project),
                                              atlas_profile(authored) if selected is None else selected)
            vault_path=os.environ.get('IW_ATLAS_VAULT')
            if authored.get('knowledge_packs'):
                available={pack['pack']:pack['version'] for pack in (Vault(vault_path).packs() if vault_path else [])}
                report['knowledge']['requested_packs']=[
                    {**pack,'status':'available' if available.get(pack['id'])==pack['version'] else 'missing'}
                    for pack in authored['knowledge_packs']]
            if 'offline_query' in data:
                if not vault_path:
                    raise ValueError('Configure IW_ATLAS_VAULT to use offline evidence')
                retrieval=search_passages(Vault(vault_path),data['offline_query'],
                                          pack=data.get('offline_pack','core'),
                                          snapshot=data.get('offline_snapshot'),public_only=True)
                attach_evidence(report,retrieval)
            fingerprint=atlas_digest(report)
            if operation=='preview':
                return request.send(200,{'contract':report,'digest':fingerprint})
            if data.get('confirm') is not True or data.get('digest')!=fingerprint:
                return request.send(409,{'error':'Confirm a current engineering preview first'})
        else:
            current=atlas_current(project)
            if not current or current['stale']:
                return request.send(409,{'error':'Generate an engineering report for the current contract first'})
            report=current['contract']
            if operation=='validate':
                results=atlas_validate_artifacts(report,data.get('artifacts',[]))
                return request.send(200,{'artifacts':results,
                                      'policies':atlas_policies(report,data.get('evidence',[]),data.get('exceptions')),
                                      'drift':drift_review(project, [], results, baseline=project)})
            if data.get('confirm') is not True or data.get('digest')!=current['digest']:
                return request.send(409,{'error':'Confirm the current engineering report before reviewing'})
            report=atlas_decide(report,data.get('decision'),data.get('state'),data.get('reason'))
        store_atlas_contract(project,report)
        save_project(project,folder)
    return request.send(200,atlas_current(project))


def get_coverage(request, _match):
    path = os.environ.get('IW_ATLAS_VAULT')
    return request.send(200, coverage(Vault(path) if path else None))


GET = (
    ('/api/atlas/v1/catalog', get_catalog),
    ('/api/atlas/v1/coverage', get_coverage),
    ('/api/projects/([a-f0-9]{32})/engineering', get_sidecar),
)

POST = (
    ('/api/projects/([a-f0-9]{32})/engineering/(preview|save|review|validate)', update_sidecar),
)
