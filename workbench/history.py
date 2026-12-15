"""Contract snapshots, semantic diffs, backups, and import updates."""

import hashlib
import io
import json
import uuid
import zipfile
from copy import deepcopy

from .common import utc
from .contracts import LIMITS, LINKS, import_contract, import_preview, portable_contract, set_reference_relationships
from .handoff import lines
from .models import reconcile_reference_links
from .portable_schema import FIELDS, LIST_FIELDS, VERSION
from .storage import existing_upload

SNAPSHOT_FIELDS = ('title','summary','audience','goals','non_goals','technical','constraints',
                   'design_system','architecture','workflow','conflicts','notes',
                   'requirements','references','screens','journeys','tasks','bank','status',
                   '_contract_schema','_portable_lists','_source_contract_schema','_migrated_from',*FIELDS)

def snapshot_content(project):
    return {'schema_version':project.get('_contract_schema','1.6'),
            **{key:deepcopy(project[key]) for key in SNAPSHOT_FIELDS if key in project}}


def snapshot_metadata(snapshot):
    return {key:value for key,value in snapshot.items() if key != 'contract'}


def create_snapshot(project, label, notes, *, content=None):
    history = project.setdefault('_snapshots', [])
    contract = snapshot_content(project) if content is None else content
    body = json.dumps(contract, ensure_ascii=False, sort_keys=True).encode('utf-8')
    if len(history) >= 30 or sum(item['size'] for item in history) + len(body) > 20*1024*1024:
        raise ValueError('Snapshot limit reached. Export a backup and remove a snapshot first.')
    if not isinstance(label,str) or not label.strip() or not isinstance(notes,str):
        raise ValueError('A snapshot label is required')
    snapshot = {'id':uuid.uuid4().hex, 'label':label.strip()[:150], 'notes':notes[:4000],
                'schema_version':contract['schema_version'], 'timestamp':utc(), 'size':len(body),
                'hash':hashlib.sha256(body).hexdigest(), 'contract':contract}
    history.append(snapshot)
    return snapshot_metadata(snapshot)


def get_snapshot(project, ident):
    for snapshot in project.get('_snapshots', []):
        if snapshot['id'] == ident:
            return snapshot
    raise ValueError('Snapshot not found')


def semantic_diff(before, after):
    changes = []
    def walk(left, right, path=''):
        if left == right:
            return
        if isinstance(left, list) and isinstance(right, list):
            if all(isinstance(x,dict) and isinstance(x.get('id'),str) for x in left+right):
                left_map = {x['id']:x for x in left}
                right_map = {x['id']:x for x in right}
                if len(left_map)==len(left) and len(right_map)==len(right):
                    return walk(left_map, right_map, path)
            if all(isinstance(x,str) for x in left+right) and path.rsplit('/',1)[-1] in (
                'related_requirements','reference_ids','requirement_ids','dependencies','depends_on'
            ) and sorted(left)==sorted(right):
                return
        if isinstance(left, dict) and isinstance(right, dict):
            for key in sorted(left.keys() | right.keys()):
                field = path+'/'+key.replace('~','~0').replace('/','~1')
                if key not in left:
                    changes.append({'type':'added','path':field,'after':right[key]})
                elif key not in right:
                    changes.append({'type':'removed','path':field,'before':left[key]})
                else:
                    walk(left[key],right[key],field)
        else:
            changes.append({'type':'modified','path':path,'before':left,'after':right})
    walk(before, after)
    return changes


def _merge_authored(draft, payload, project):
    draft['_contract_schema']=VERSION
    if project.get('_contract_schema')!=VERSION:
        draft['_migrated_from']=project.get('_source_contract_schema','1.6')
    for key in FIELDS:
        if key not in payload:
            continue
        value=payload[key]
        if isinstance(value,list):
            records={row['id']:row for row in draft.get(key,[])}
            records.update({row['id']:deepcopy(row) for row in value})
            draft[key]=list(records.values())
        else:
            draft[key]={**draft.get(key,{}),**deepcopy(value)}
    for key in LIST_FIELDS:
        original=payload.get('project',{}).get(key)
        if isinstance(original,list) and '\n'.join(original)==draft[key]:
            draft.setdefault('_portable_lists',{})[key]=deepcopy(original)
    for index,operation in enumerate(payload.get('operations',[])):
        _,*parts=operation['path'].split('/')
        if operation['op']=='clear' and len(parts)==2 and parts[0]=='project' and parts[1] in (
                'summary','audience','technical','goals','non_goals','constraints'):
            draft[parts[1]]=''
            draft.get('_portable_lists',{}).pop(parts[1],None)
        elif operation['op']=='delete' and len(parts)==2 and parts[0] in ('decisions','questions','capabilities','trace_links','artifacts'):
            collection=draft.get(parts[0],[])
            target=next((row for row in collection if row['id']==parts[1]),None)
            if target is None:
                raise ValueError(f'/operations/{index}/path: unknown authored record')
            collection.remove(target)
        else:
            raise ValueError(f'/operations/{index}/path: unsupported clear or delete target')


def merge_project_update(project, payload):
    """Build a draft and a stable preview without writing to disk."""
    if not isinstance(payload,dict) or not isinstance(payload.get('project',{}),dict):
        raise ValueError('/project: expected a contract object')
    identity = dict(payload.get('project',{}))
    identity.setdefault('title',project['title'])
    delta = dict(payload,project=identity)
    validation = import_preview(delta,existing=project)
    if validation['errors']:
        return validation, None, None
    incoming = import_contract(delta,existing=project)
    draft = deepcopy(project)
    warnings = []

    def supplied(record, key):
        value = record.get(key)
        if isinstance(value,str):
            return bool(value.strip()) and value.strip() != 'NOT_SPECIFIED'
        return bool(value)

    for key in ('title','summary','audience','technical','goals','non_goals','constraints',
                'design_system','architecture','workflow','conflicts','notes'):
        original = identity if key in identity else delta
        if supplied(original,key):
            if key in ('goals','non_goals','constraints'):
                combined = dict.fromkeys(lines(draft.get(key,''))+lines(incoming[key]))
                if len('\n'.join(combined)) > 30000:
                    raise ValueError(f'/project/{key}: combined text exceeds 30,000 characters')
                draft[key] = '\n'.join(combined)
            else:
                draft[key] = incoming[key]

    def merge_records(kind, destination, raw_rows, normalized, limit):
        by_id = {row['id']:row for row in destination}
        incoming_ids = {row['id'] for row in normalized}
        if len(incoming_ids)!=len(raw_rows) or len(by_id)!=len(destination):
            raise ValueError(f'/{kind}: ambiguous or excessive records')
        for raw, row in zip(raw_rows,normalized):
            target = by_id.get(row['id'])
            if target is None:
                candidate = dict(row)
                if kind=='requirements' and candidate['policy']=='locked':
                    candidate['policy']='approval'
                if kind=='journeys':
                    candidate.update(status='not_run',actual='')
                if kind=='tasks':
                    candidate.update(status='todo',evidence='')
                destination.append(candidate)
                continue
            locked = kind=='requirements' and target.get('policy')=='locked'
            protected = {'status','actual','evidence'} if kind in ('tasks','journeys') else set()
            for key in row:
                if key in ('id','filename','availability') or key in protected or not supplied(raw,key):
                    continue
                if key in LINKS.get(kind,{}):
                    target[key] = list(dict.fromkeys(target.get(key,[])+row[key]))
                elif kind=='requirements' and key=='policy' and row[key]=='locked' and not locked:
                    warnings.append(f"{row['id']}: locking requires manual approval")
                elif locked:
                    if target.get(key)!=row[key]:
                        warnings.append(f"{row['id']}: locked field /{key} kept")
                else:
                    target[key] = row[key]
        if len(destination)>limit:
            raise ValueError(f'/{kind}: combined records exceed {limit}')

    for kind,limit in LIMITS.items():
        merge_records(kind,draft.setdefault(kind,[]),delta.get(kind,[]),incoming[kind],limit)
    bank = draft.setdefault('bank',{'skills':[],'roles':[],'documents':{}})
    raw_bank = delta.get('bank',{})
    for kind,limit in (('skills',60),('roles',200)):
        merge_records(kind,bank.setdefault(kind,[]),raw_bank.get(kind,[]),incoming['bank'][kind],limit)
    for name,body in incoming['bank']['documents'].items():
        if body.strip():
            bank.setdefault('documents',{})[name] = body
    reconcile_reference_links(draft)
    if delta.get('schema_version')==VERSION:
        try:
            _merge_authored(draft,delta,project)
        except ValueError as error:
            return {'errors':[str(error)],'warnings':warnings},None,None
        merged=import_preview(portable_contract(draft))
        if merged['errors']:
            return {'errors':merged['errors'],'warnings':warnings},None,None

    embedded = {ref['id']:raw['image_data'] for ref,raw in zip(incoming['references'],delta.get('references',[]))
                if raw.get('image_data')}
    images = {'references':[{'image_data':embedded[ref['id']]} if ref['id'] in embedded else {}
                             for ref in draft['references']]}
    reference_report = validation['reference_import']
    set_reference_relationships(reference_report, draft)
    changes = semantic_diff(snapshot_content(project),snapshot_content(draft))
    if not changes and not embedded:
        return {'errors':['No changes to apply'], 'warnings':warnings,
                'reference_import':reference_report}, None, None
    draft['status'] = 'draft'
    draft['version'] = project['version']+1
    create_snapshot(draft,f"Before update {draft['version']}","Saved contract before JSON update",
                    content=snapshot_content(project))
    digest = hashlib.sha256(json.dumps([project['id'],project['version'],payload],ensure_ascii=False,
                                       sort_keys=True).encode('utf-8')).hexdigest()
    return {'errors':[], 'warnings':warnings, 'id':project['id'], 'title':project['title'],
            'version':draft['version'],'digest':digest,'changes':changes,
            'embedded_images':sorted(embedded), 'reference_import':reference_report}, draft, images


def snapshot_warnings(project, contract):
    return [ref['id'] for ref in contract.get('references', [])
            if ref.get('filename') and not (
                (asset := existing_upload(project['id'], ref['filename'])) and asset.is_file())]


def history_backup(project):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('project.json',json.dumps(project,ensure_ascii=False,indent=2))
        versions = [project] + [row['contract'] for row in project.get('_snapshots', [])]
        assets = {ref.get('filename') for version in versions for ref in version.get('references', [])}
        for name in sorted(x for x in assets if x):
            asset = existing_upload(project['id'],name)
            if asset and asset.is_file():
                archive.writestr('uploads/'+name,asset.read_bytes())
    return buffer.getvalue()
