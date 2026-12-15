"""HTTP endpoints for contracts."""

import base64
import io
import json
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..audit import contract_audit, traceability
from ..change_review import advisory_changes, completeness_review, drift_review, impact_report, regression_report, segments
from ..contracts import compatibility_losses, import_contract, import_preview, portable_contract
from ..context_packet import compile_packet, retrieve_record
from ..evidence import evidence_report
from ..handoff import generate_package
from ..history import (
    SNAPSHOT_FIELDS,
    create_snapshot,
    get_snapshot,
    history_backup,
    merge_project_update,
    semantic_diff,
    snapshot_content,
    snapshot_metadata,
    snapshot_warnings,
)
from ..images import restore_embedded_images
from ..portable_artifacts import artifact_states, preview_artifact
from ..portable_schema import VERSION, fingerprint
from ..settings import MAX_BODY
from ..storage import (
    MUTATIONS,
    public_project,
    read_project,
    read_stored_project,
    save_project,
    stored_project_folder,
)

def get_json(request, match):
    project=read_project(match.group(1))
    params=parse_qs(urlparse(request.path).query)
    version=params.get('schema_version',[None])[0]
    images=params.get('include_images',['0'])[0]=='1'
    if version=='1.6' and project.get('_contract_schema')==VERSION:
        losses=compatibility_losses(project)
        digest=fingerprint([project['id'],project['version'],losses,images])
        if params.get('preview',['0'])[0]=='1':
            return request.send(200,{'schema_version':'1.6','losses':losses,'digest':digest,
                                     'project_version':project['version']})
        if params.get('confirm',[''])[0]!=digest:
            return request.send(409,{'error':'Confirm the compatibility loss report first','losses':losses})
    result=portable_contract(project,embed_images=images,version=version)
    if version==VERSION and project.get('_contract_schema')!=VERSION:
        preview=import_preview(result)
        if preview['errors']:
            return request.send(422,{'error':'Resolve legacy data before upgrading','errors':preview['errors']})
    return request.send(200,result)


def get_history(request, match):
    p=read_project(match.group(1))
    if match.group(2)=='backup':
        return request.send_bytes(history_backup(p),'application/zip',
                         {'Content-Disposition':'attachment; filename="intent-history-backup.zip"'})
    if match.group(2)=='diff':
        params=parse_qs(urlparse(request.path).query)
        left=get_snapshot(p,params.get('from',[''])[0])
        target=params.get('to',['current'])[0]
        right=snapshot_content(p) if target=='current' else get_snapshot(p,target)['contract']
        changes=semantic_diff(left['contract'],right)
        paths=[segments(change['path']) for change in changes]
        requirement_ids={path[1] for path in paths if len(path)>1 and path[0]=='requirements'}
        impact=impact_report(right,requirement_ids)
        baseline_impact=impact_report(left['contract'],requirement_ids)
        known={row['id'] for row in impact['affected']}
        impact['affected'].extend(row for row in baseline_impact['affected'] if row['id'] not in known)
        evidence = evidence_report(p,{})['rows'] if target == 'current' else []
        regression=regression_report(left['contract'],right,changes,evidence=evidence)
        return request.send(200,{'changes':changes,'advisory':advisory_changes(changes),
                              'impact':impact,'regression':regression,
                              'drift':drift_review(right,requirement_ids,evidence,
                                                  baseline=left['contract'],regression=regression),
                              'missing_assets':sorted(set(snapshot_warnings(p,left['contract']) + snapshot_warnings(p,right))),
                              'version':p['version']})
    return request.send(200,[snapshot_metadata(x) for x in reversed(p.get('_snapshots',[]))])


def get_traceability(request, match):
    return request.send(200,traceability(read_project(match.group(1))))


def get_completeness(request, match):
    return request.send(200,completeness_review(portable_contract(read_project(match.group(1)))))


def get_impact(request, match):
    project = read_project(match.group(1))
    params = parse_qs(urlparse(request.path).query)
    ident = params.get('requirement', [''])[0]
    if ident not in {row['id'] for row in project.get('requirements', [])}:
        raise ValueError('Unknown requirement for impact review')
    return request.send(200, impact_report(portable_contract(project), [ident]))


def get_portable_artifacts(request, match):
    project=read_project(match.group(1))
    return request.send(200,{'artifacts':artifact_states(project)})


def update_portable_artifacts(request, match):
    data=request.json_body()
    folder=stored_project_folder(match.group(1))
    with MUTATIONS:
        project=read_stored_project(folder)
        preview=preview_artifact(project,data)
        if match.group(2)=='preview':
            return request.send(200,preview)
        if data.get('confirm') is not True or data.get('digest')!=preview['digest']:
            return request.send(409,{'error':'Confirm a current sidecar preview first'})
        artifacts=project.setdefault('_portable_artifacts',{})
        size=sum(len(json.dumps(item['content'],ensure_ascii=True)) for key,item in artifacts.items()
                 if key!=preview['id'])+len(json.dumps(data['content'],ensure_ascii=True))
        if size>4*1024*1024:
            raise ValueError('Stored sidecars exceed 4 MiB')
        artifacts[preview['id']]={**preview,'content':data['content']}
        save_project(project,folder)
    return request.send(200,{'artifact':preview})


def get_audit(request, match):
    return request.send(200,contract_audit(read_project(match.group(1))))


def get_install_manifest(request, match):
    p=read_project(match.group(1))
    zipped=zipfile.ZipFile(io.BytesIO(generate_package(p)))
    entries=[];total=0
    for name in zipped.namelist():
        if name.startswith('/') or '..' in Path(name).parts or name.endswith('/'):continue
        body=zipped.read(name);total+=len(body)
        if total>MAX_BODY:raise ValueError('Install package is too large for direct install; use ZIP export')
        entries.append({'path':name,'data':base64.b64encode(body).decode('ascii')})
    return request.send(200,{'files':entries,'status':p['status'],'project':p['title'],'version':p['version']})


def get_handoff(request, match):
    p=read_project(match.group(1))
    params=parse_qs(urlparse(request.path).query)
    profile=params.get('profile',['codex'])[0]
    if 'task' in params:
        packet = handoff_packet(p, profile, params)
        if 'retrieve' in params:
            if params.get('digest', [''])[0] != packet['digest']:
                return request.send(409, {'error': 'Refresh the context packet before retrieval.'})
            return request.send(200, retrieve_record(p, packet, params['retrieve'][0]))
        return request.send(200, packet)
    with zipfile.ZipFile(io.BytesIO(generate_package(p,profile,allow_fallback=params.get('fallback')==['generic']))) as archive:
        return request.send(200,json.loads(archive.read('HANDOFF_MANIFEST.json')))


def handoff_packet(project, profile, params):
    return compile_packet(project, profile, params['task'][0],
                          int(params['limit'][0]) if 'limit' in params else None,
                          reserve=int(params.get('reserve', ['0'])[0]),
                          overhead=int(params.get('overhead', ['0'])[0]))


def get_export(request, match):
    p=read_project(match.group(1));params=parse_qs(urlparse(request.path).query)
    profile=params.get('profile',[None])[0]
    if params.get('version',[str(p['version'])])[0]!=str(p['version']):
        return request.send(409,{'error':'Project changed. Refresh the handoff preview.'})
    if 'task' in params:
        packet = handoff_packet(p, profile or 'codex', params)
        if packet['issues'] or params.get('digest', [''])[0] != packet['digest']:
            return request.send(409, {'error': 'Review the current context preview and resolve any blockers.'})
        return request.send(200, packet, headers={'Content-Disposition': 'attachment; filename="intent-context.json"'})
    payload=generate_package(p,profile,include_engineering=params.get('include_engineering',['0'])[0]=='1',
                             allow_fallback=params.get('fallback')==['generic'])
    return request.send_bytes(payload,'application/zip',{'Content-Disposition':'attachment; filename="intent-contract.zip"'})


def update_history(request, history):
    data=request.json_body()
    with MUTATIONS:
        p=read_project(history.group(1))
        operation=history.group(2)
        if operation:
            snapshot=get_snapshot(p,data.get('id'))
            if data.get('confirm') is not True:
                raise ValueError('Explicit confirmation required')
            if operation=='remove':
                p['_snapshots'].remove(snapshot)
            else:
                if data.get('version')!=p['version']:
                    raise ValueError('Current version changed. Preview the restore again.')
                create_snapshot(p,'Before restore',snapshot['label'])
                for key in SNAPSHOT_FIELDS:
                    p.pop(key,None)
                p.update({key:value for key,value in snapshot['contract'].items() if key in SNAPSHOT_FIELDS})
                p['status']='draft'
                p['version']+=1
                create_snapshot(p,'Restored '+snapshot['label'],f"Source {snapshot['id']}")
        else:
            create_snapshot(p,data.get('label'),data.get('notes',''))
        save_project(p)
    return request.send(200,public_project(p))


def update_from_json(request, update):
    data=request.json_body()
    if not isinstance(data,dict):
        raise ValueError('Expected update options')
    folder=stored_project_folder(update.group(1))
    with MUTATIONS:
        current=read_stored_project(folder)
        preview,draft,images=merge_project_update(current,data.get('contract'))
        if update.group(2):
            return request.send(200,preview)
        if preview['errors']:
            raise ValueError('; '.join(preview['errors'][:12]))
        if data.get('confirm') is not True or data.get('digest')!=preview['digest']:
            raise ValueError('Confirm a current update preview first')
        written=[]
        try:
            restore_embedded_images(draft,images,written=written)
            create_snapshot(draft,f"Update {draft['version']}","Imported JSON draft")
            save_project(draft,folder)
        except (ValueError,OSError):
            for asset in written:
                asset.unlink(missing_ok=True)
            raise
    return request.send(200,import_response(draft,preview,written))


def preview_import(request, _match):
    return request.send(200,import_preview(request.json_body()))


def import_response(project, preview, written):
    records = preview['reference_import']['records']
    return {**public_project(project), 'import_result': {
        'requirements_total': len(project['requirements']),
        'references_total': len(project['references']),
        'references_created': sum(record['action']=='create' for record in records),
        'references_updated': sum(record['action']=='update' for record in records),
        'images_written': len(written),
    }}


def import_json(request, _match):
    data=request.json_body()
    payload=data.get('contract') if isinstance(data,dict) and 'contract' in data else data
    preview=import_preview(payload)
    if preview['errors']:raise ValueError('; '.join(preview['errors'][:12]))
    if payload['schema_version']==VERSION and (data.get('confirm') is not True or
                                                 data.get('digest')!=preview['digest']):
        raise ValueError('Confirm a current Schema 1.7 import preview first')
    p=import_contract(payload)
    written=[]
    try:
        restore_embedded_images(p,payload,written=written)
        save_project(p)
    except (ValueError,OSError):
        for asset in written:
            asset.unlink(missing_ok=True)
        raise
    return request.send(201,import_response(p,preview,written))


GET = (
    ('/api/projects/([a-f0-9]{32})/json', get_json),
    ('/api/projects/([a-f0-9]{32})/history(?:/(diff|backup))?', get_history),
    ('/api/projects/([a-f0-9]{32})/completeness', get_completeness),
    ('/api/projects/([a-f0-9]{32})/impact', get_impact),
    ('/api/projects/([a-f0-9]{32})/traceability', get_traceability),
    ('/api/projects/([a-f0-9]{32})/portable-artifacts', get_portable_artifacts),
    ('/api/projects/([a-f0-9]{32})/audit', get_audit),
    ('/api/projects/([a-f0-9]{32})/install-manifest', get_install_manifest),
    ('/api/projects/([a-f0-9]{32})/handoff', get_handoff),
    ('/api/projects/([a-f0-9]{32})/export', get_export),
)

POST = (
    ('/api/projects/([a-f0-9]{32})/portable-artifacts/(preview|apply)', update_portable_artifacts),
    ('/api/projects/([a-f0-9]{32})/history(?:/(restore|remove))?', update_history),
    ('/api/projects/([a-f0-9]{32})/import-update(?:/(preview))?', update_from_json),
    ('/api/import/preview', preview_import),
    ('/api/import', import_json),
)
