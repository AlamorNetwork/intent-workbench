"""HTTP endpoints for contracts."""

import base64
import io
import json
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..audit import contract_audit, traceability
from ..contracts import import_contract, import_preview, portable_contract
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
    return request.send(200,portable_contract(read_project(match.group(1)),embed_images=parse_qs(urlparse(request.path).query).get('include_images',['0'])[0]=='1'))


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
        return request.send(200,{'changes':semantic_diff(left['contract'],right),
                              'missing_assets':sorted(set(snapshot_warnings(p,left['contract']) + snapshot_warnings(p,right))),
                              'version':p['version']})
    return request.send(200,[snapshot_metadata(x) for x in reversed(p.get('_snapshots',[]))])


def get_traceability(request, match):
    return request.send(200,traceability(read_project(match.group(1))))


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
    profile=parse_qs(urlparse(request.path).query).get('profile',['codex'])[0]
    with zipfile.ZipFile(io.BytesIO(generate_package(p,profile))) as archive:
        return request.send(200,json.loads(archive.read('HANDOFF_MANIFEST.json')))


def get_export(request, match):
    p=read_project(match.group(1));params=parse_qs(urlparse(request.path).query)
    profile=params.get('profile',[None])[0]
    if params.get('version',[str(p['version'])])[0]!=str(p['version']):
        return request.send(409,{'error':'Project changed. Refresh the handoff preview.'})
    payload=generate_package(p,profile)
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
    return request.send(200,public_project(draft))


def preview_import(request, _match):
    return request.send(200,import_preview(request.json_body()))


def import_json(request, _match):
    payload=request.json_body();preview=import_preview(payload)
    if preview['errors']:raise ValueError('; '.join(preview['errors'][:12]))
    p=import_contract(payload);restore_embedded_images(p,payload);save_project(p);return request.send(201,p)


GET = (
    ('/api/projects/([a-f0-9]{32})/json', get_json),
    ('/api/projects/([a-f0-9]{32})/history(?:/(diff|backup))?', get_history),
    ('/api/projects/([a-f0-9]{32})/traceability', get_traceability),
    ('/api/projects/([a-f0-9]{32})/audit', get_audit),
    ('/api/projects/([a-f0-9]{32})/install-manifest', get_install_manifest),
    ('/api/projects/([a-f0-9]{32})/handoff', get_handoff),
    ('/api/projects/([a-f0-9]{32})/export', get_export),
)

POST = (
    ('/api/projects/([a-f0-9]{32})/history(?:/(restore|remove))?', update_history),
    ('/api/projects/([a-f0-9]{32})/import-update(?:/(preview))?', update_from_json),
    ('/api/import/preview', preview_import),
    ('/api/import', import_json),
)
