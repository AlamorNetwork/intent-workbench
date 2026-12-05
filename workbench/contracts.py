"""Portable contract import, preview, and serialization."""

import base64
import json
import mimetypes

from .bank import norm_bank
from .images import restore_embedded_images
from .models import (
    default_project,
    norm_journey,
    norm_reference,
    norm_requirement,
    norm_screen,
    norm_task,
    reconcile_reference_links,
)
from .settings import ROOT
from .storage import existing_upload

def import_contract(payload):
    if not isinstance(payload,dict):raise ValueError('JSON root must be an object')
    if payload.get('schema_version') not in ('1.0','1.1','1.2','1.3','1.4','1.5','1.6'):raise ValueError('Unsupported schema_version; expected 1.0–1.6')
    src=payload.get('project')
    if not isinstance(src,dict):raise ValueError('Missing project object')
    title=str(src.get('title') or '').strip()
    if not title:raise ValueError('project.title is required')
    reqs=payload.get('requirements',[])
    refs=payload.get('references',[])
    if not isinstance(reqs,list) or len(reqs)>500:raise ValueError('requirements must be a list of at most 500')
    if not isinstance(refs,list) or len(refs)>100:raise ValueError('references must be a list of at most 100')
    p=default_project(title[:150])
    for key in ('summary','audience','goals','non_goals','technical','constraints'):
        val=src.get(key,'')
        if isinstance(val,list):val='\n'.join(str(v) for v in val)
        p[key]=str(val)[:30000]
    p['requirements']=[norm_requirement(r,i) for i,r in enumerate(reqs)]
    p['references']=[norm_reference(r,i) for i,r in enumerate(refs)]
    p['screens']=[norm_screen(x,i) for i,x in enumerate(payload.get('screens',[]))] if isinstance(payload.get('screens',[]),list) and len(payload.get('screens',[]))<=200 else []
    p['journeys']=[norm_journey(x,i) for i,x in enumerate(payload.get('journeys',[]))] if isinstance(payload.get('journeys',[]),list) and len(payload.get('journeys',[]))<=200 else []
    for key in ('design_system','architecture','workflow','conflicts','notes'):
        val=payload.get(key,'')
        p[key]=str(val)[:80000] if isinstance(val,str) else json.dumps(val,ensure_ascii=False,indent=2)[:80000]
    p['bank']=norm_bank({'bank':payload.get('bank',{})})
    tasks=payload.get('tasks',[])
    if not isinstance(tasks,list) or len(tasks)>500:raise ValueError('tasks must be a list of at most 500')
    p['tasks']=[norm_task(t,i) for i,t in enumerate(tasks)]
    p['status']='draft'  # Imported AI output always needs human review
    return reconcile_reference_links(p)

LINKS = {
    'requirements': {'dependencies': 'requirements', 'reference_ids': 'references'},
    'references': {'related_requirements': 'requirements'},
    'screens': {'related_requirements': 'requirements'},
    'journeys': {'related_requirements': 'requirements'},
    'tasks': {'requirement_ids': 'requirements', 'depends_on': 'tasks'},
}
LIMITS = dict(zip(LINKS, (500,100,200,200,500)))


def import_preview(payload, existing=None):
    if not isinstance(payload, dict):
        raise ValueError('/: expected an object')
    if payload.get('schema_version') not in tuple(f'1.{i}' for i in range(7)):
        raise ValueError('/schema_version: supported versions are 1.0 through 1.6')
    project = payload.get('project')
    if not isinstance(project, dict):
        raise ValueError('/project: expected an object')
    if not isinstance(project.get('title'), str) or not project['title'].strip():
        raise ValueError('/project/title: expected nonempty text')
    errors = []
    ids = {}
    template = json.loads((ROOT/'template_v0.9.json').read_text('utf-8'))

    def check_fields(record, fields, path, text_or_list=()):
        for key, sample in fields.items():
            if key not in record:
                continue
            value = record[key]
            if key in text_or_list and isinstance(value, str):
                continue
            if not isinstance(value, type(sample)) or (
                isinstance(sample, list) and any(not isinstance(v, str) for v in value)
            ):
                errors.append(f'{path}/{key}: invalid field type')

    check_fields(project, template['project'], '/project', ('goals','non_goals','constraints'))
    bank = payload.get('bank', {})
    if not isinstance(bank, dict):
        errors.append('/bank: expected an object')
    else:
        for key in ('skills','roles'):
            rows = bank.get(key, [])
            if not isinstance(rows,list) or any(not isinstance(row,dict) for row in rows):
                errors.append(f'/bank/{key}: expected a list of objects')
        if not isinstance(bank.get('documents', {}), dict):
            errors.append('/bank/documents: expected an object')
    for kind, limit in LIMITS.items():
        collection = payload.get(kind, [])
        ids[kind] = set()
        if not isinstance(collection, list) or len(collection) > limit:
            errors.append(f'/{kind}: expected at most {limit} records')
            continue
        for index, item in enumerate(collection):
            path = f'/{kind}/{index}'
            if not isinstance(item, dict):
                errors.append(f'{path}: expected an object')
                continue
            check_fields(item, template[kind][0], path)
            ident = item.get('id')
            if not isinstance(ident, str) or not ident.strip():
                if 'id' in item or payload['schema_version'] == '1.6' or existing is not None:
                    errors.append(f'{path}/id: expected a nonempty identifier')
            elif ident.strip() in ids[kind]:
                errors.append(f'{path}/id: duplicate {ident}')
            else:
                ids[kind].add(ident.strip())
    if errors:
        return {'errors': errors}
    project = import_contract(payload)
    normalized = {kind:{row['id'] for row in project[kind]} for kind in LINKS}
    for kind, fields in LINKS.items():
        if len(normalized[kind]) != len(project[kind]):
            errors.append(f'/{kind}: duplicate IDs after normalization')
        for index, item in enumerate(payload.get(kind, [])):
            for field, target in fields.items():
                target_ids = normalized[target]
                if existing is not None:
                    target_ids = target_ids | {row['id'] for row in existing.get(target,[])}
                for ident in item.get(field, []):
                    if ident.strip() not in target_ids:
                        errors.append(f'/{kind}/{index}/{field}: unknown ID {ident}')
    if errors:
        return {'errors': errors}
    try:
        restore_embedded_images(project, payload, preview=True)
    except ValueError as exc:
        return {'errors': [f'/references: {exc}']}
    references = [
        {'id': ref['id'], 'status': 'embedded' if raw.get('image_data') else
         'url_only' if ref.get('url') else 'unavailable'}
        for ref, raw in zip(project['references'], payload.get('references', []))
    ]
    return {'errors': [], 'title': project['title'], 'schema_version': payload['schema_version'],
            'counts': {key: len(project[key]) for key in LINKS}, 'references': references}


def portable_contract(p,embed_images=False):
    refs=[]
    for r in p.get('references',[]):
        item={k:v for k,v in r.items() if k!='filename'}
        item['image_status']='not_attached'
        filename=r.get('filename')
        img=existing_upload(p['id'],filename)
        if img and img.is_file():
            item['image_status']='attached'
            if embed_images:
                raw=img.read_bytes()
                if len(raw)>8*1024*1024:raise ValueError('Image too large to embed in JSON (8 MB limit). Use ZIP export.')
                mime=mimetypes.guess_type(filename)[0] or 'image/png'
                item['image_data']='data:'+mime+';base64,'+base64.b64encode(raw).decode('ascii')
        elif item.get('url'):
            item['image_status']='external_url_only'
        refs.append(item)
    return {'schema_version':'1.6', 'tasks':p.get('tasks',[]), 'bank':norm_bank(p), 'project':{k:p.get(k,'') for k in ('title','summary','audience','goals','non_goals','technical','constraints')},
      'requirements':p.get('requirements',[]), 'screens':p.get('screens',[]),'journeys':p.get('journeys',[]),
      'references':refs,
      **{key:p.get(key,'') for key in ('design_system','architecture','workflow','conflicts','notes')}}


# Include contract content and asset pointers, excluding mutable workbench metadata.
