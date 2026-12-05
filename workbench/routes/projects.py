"""HTTP endpoints for projects."""

import uuid
from datetime import datetime, timezone

from ..audit import contract_audit
from ..bank import norm_bank
from ..models import (
    default_project,
    norm_journey,
    norm_reference,
    norm_requirement,
    norm_screen,
    norm_task,
    reconcile_reference_links,
)
from ..settings import ALLOWED_MIME, IMAGE_MIME, MAX_BODY
from ..storage import (
    MUTATIONS,
    existing_upload,
    list_projects,
    project_dir,
    public_project,
    read_project,
    read_stored_project,
    save_project,
    stored_project_folder,
    upload_file,
)

def get_projects(request, match):
    path=match.string
    return request.send(200, list_projects(deleted=path=='/api/trash'))


def get_project(request, match):
    return request.send(200,public_project(read_project(match.group(1))))


def get_image(request, match):
    p=read_project(match.group(1))
    # Only serve an asset recorded in project storage. The requested
    # filename selects a reference; filesystem access uses its saved name.
    filename=next((ref.get('filename') for ref in p.get('references',[])
                   if ref.get('filename') == match.group(2)),None)
    asset=existing_upload(p['id'],filename)
    if asset is None or not asset.is_file():
        raise FileNotFoundError('Image not in project')
    return request.send_file(asset,IMAGE_MIME.get(asset.suffix,'application/octet-stream'))


def update_lifecycle(request, lifecycle):
    data=request.json_body()
    if not isinstance(data,dict) or data.get('confirm') is not True:
        raise ValueError('Explicit confirmation required')
    pid,operation=lifecycle.groups()
    with MUTATIONS:
        folder=stored_project_folder(pid)
        project=read_stored_project(folder,include_deleted=operation=='restore')
        if operation=='trash':
            if type(data.get('version')) is not int or data['version']!=project['version']:
                return request.send(409,{'error':'Project changed. Reopen it before deleting.'})
            project['_deleted_at']=datetime.now(timezone.utc).isoformat()
        else:
            if not project.get('_deleted_at') or project['_deleted_at']!=data.get('deleted_at'):
                return request.send(409,{'error':'Trash entry changed. Refresh the trash list.'})
            del project['_deleted_at']
        save_project(project,folder)
    return request.send(200,{'id':pid})


def create_project(request, _match):
    data=request.json_body();title=str(data.get('title') or '').strip()
    if not title:raise ValueError('Project title is required')
    p=default_project(title[:150]);save_project(p);return request.send(201,p)


def upload_reference(request, match):
    mime=request.headers.get('Content-Type','').split(';')[0].lower()
    if mime not in ALLOWED_MIME:raise ValueError('Only PNG/JPEG/WebP/GIF images are accepted')
    payload=request.body()
    if not payload or len(payload)>MAX_BODY:raise ValueError('Invalid image size')
    signatures={'image/png':payload.startswith(b'\x89PNG\r\n\x1a\n'),'image/jpeg':payload.startswith(b'\xff\xd8\xff'),'image/webp':payload.startswith(b'RIFF') and payload[8:12]==b'WEBP','image/gif':payload[:6] in (b'GIF87a',b'GIF89a')}
    if not signatures[mime]:raise ValueError('Invalid image signature')
    with MUTATIONS:
        p=read_project(match.group(1))
        name=uuid.uuid4().hex+ALLOWED_MIME[mime]
        d=project_dir(p['id'])/'uploads';d.mkdir(exist_ok=True)
        asset = upload_file(p['id'],name)
        with asset.open('xb') as target:
            target.write(payload)
        numbers = []
        for ref in p.get('references',[]):
            ident = ref.get('id','')
            end = len(ident)
            while end and ident[end-1] in '0123456789':
                end -= 1
            if end < len(ident):
                numbers.append(int(ident[end:]))
        next_id = max(numbers, default=0) + 1
        ref={'id':f'REF-{next_id:03d}','filename':name,'name':request.headers.get('X-File-Name','Reference image')[:150],'notes':'','preserve':'','modify':'','mode':'inspiration','related_requirements':[]}
        p.setdefault('references',[]).append(ref);p['version']+=1;save_project(p)
        return request.send(201,public_project(p))


def update_project(request, match):
    folder=stored_project_folder(match.group(1))
    p=read_stored_project(folder);d=request.json_body()
    if not isinstance(d,dict):raise ValueError('Expected a project object')
    if 'version' in d and p['version']!=d['version']:
        return request.send(409,{'error':'Project changed. Reopen it before saving.'})
    for k in ('title','summary','audience','goals','non_goals','technical','constraints','design_system','architecture','workflow','conflicts','notes'):
        if k in d:p[k]=str(d[k])[:30000]
    if 'requirements' in d:
        req=d['requirements']
        if not isinstance(req,list) or len(req)>500:raise ValueError('Invalid requirements')
        p['requirements']=[norm_requirement(r,i) for i,r in enumerate(req)]
    if 'screens' in d:
        if not isinstance(d['screens'],list) or len(d['screens'])>200:raise ValueError('Invalid screens')
        p['screens']=[norm_screen(x,i) for i,x in enumerate(d['screens'])]
    if 'tasks' in d:
        if not isinstance(d['tasks'],list) or len(d['tasks'])>500:raise ValueError('Invalid tasks')
        p['tasks']=[norm_task(t,i) for i,t in enumerate(d['tasks'])]
    if 'journeys' in d:
        if not isinstance(d['journeys'],list) or len(d['journeys'])>200:raise ValueError('Invalid journeys')
        p['journeys']=[norm_journey(x,i) for i,x in enumerate(d['journeys'])]
    if 'references' in d:
        original={r.get('id'):r for r in p['references']}
        updated=[]
        for i,r in enumerate(d['references']):
            if not isinstance(r,dict):continue
            item=norm_reference(r,i)
            old=original.get(item['id'],{})
            item['filename']=old.get('filename','')
            updated.append(item)
        p['references']=updated
    reconcile_reference_links(p)
    if 'bank' in d:p['bank']=norm_bank({'bank':d['bank']})
    if 'status' in d and d['status'] in ('draft','approved'):
        if d['status']=='approved' and not contract_audit(p)['ready_for_approval']:raise ValueError('Contract has blocking audit issues. Fix them before approval.')
        p['status']=d['status']
    p['version']+=1;save_project(p,folder);return request.send(200,public_project(p))


GET = (
    ('/api/projects', get_projects),
    ('/api/trash', get_projects),
    ('/api/projects/([a-f0-9]{32})', get_project),
    ('/api/projects/([a-f0-9]{32})/images/([a-f0-9]{32}\\.(?:png|jpg|webp|gif))', get_image),
)

POST = (
    ('/api/projects/([a-f0-9]{32})/(trash|restore)', update_lifecycle),
    ('/api/projects', create_project),
    ('/api/projects/([a-f0-9]{32})/references', upload_reference),
)

PUT = (
    ('/api/projects/([a-f0-9]{32})', update_project),
)
