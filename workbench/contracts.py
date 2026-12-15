"""Portable contract import, preview, and serialization."""

import base64
import json
import mimetypes
from copy import deepcopy

from .bank import norm_bank
from .images import inspect_embedded_images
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
from .portable_schema import FIELDS, LIST_FIELDS, VERSION, VERSIONS, fingerprint, validate_authored

def import_contract(payload, *, existing=None):
    if not isinstance(payload,dict):raise ValueError('JSON root must be an object')
    version=payload.get('schema_version')
    if version not in VERSIONS:raise ValueError('Unsupported schema_version; expected 1.0–1.7')
    if version==VERSION:
        issues=validate_authored(payload,existing)
        if issues:
            raise ValueError('\n'.join(issues[:12]))
    src=payload.get('project')
    if not isinstance(src,dict):raise ValueError('Missing project object')
    title=str(src.get('title') or '').strip()
    if not title:raise ValueError('project.title is required')
    reqs=payload.get('requirements',[])
    refs=payload.get('references',[])
    if not isinstance(reqs,list) or len(reqs)>500:raise ValueError('requirements must be a list of at most 500')
    if not isinstance(refs,list) or len(refs)>100:raise ValueError('references must be a list of at most 100')
    p=default_project(title[:150])
    p['_source_contract_schema']=version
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
    if version==VERSION:
        p['title']=src['title']
        p['_contract_schema']=VERSION
        p['_portable_lists']={key:deepcopy(src[key]) for key in LIST_FIELDS if isinstance(src.get(key),list)}
        p.update({key:deepcopy(payload[key]) for key in FIELDS if key in payload})
    return reconcile_reference_links(p)

LINKS = {
    'requirements': {'dependencies': 'requirements', 'reference_ids': 'references'},
    'references': {'related_requirements': 'requirements'},
    'screens': {'related_requirements': 'requirements'},
    'journeys': {'related_requirements': 'requirements'},
    'tasks': {'requirement_ids': 'requirements', 'depends_on': 'tasks'},
}
LIMITS = dict(zip(LINKS, (500,100,200,200,500)))


def reference_import_preview(payload, existing):
    requirements = payload.get('requirements', [])
    references = payload.get('references', [])
    references = references if isinstance(references, list) else []
    report = {'requirements_detected': len(requirements) if isinstance(requirements, list) else 0,
              'references_detected': len(references), 'embedded_detected': 0,
              'valid_images': 0, 'invalid_images': 0, 'missing_assets': 0,
              'storage_bytes': 0, 'relationships': 0, 'records': []}
    if len(references) > LIMITS['references']:
        return report, []
    images, report['storage_bytes'], _ = inspect_embedded_images(references)
    stored = {r['id']: r for r in (existing or {}).get('references', [])}
    errors = []
    for index, raw in enumerate(references):
        if not isinstance(raw, dict):
            continue
        ident = str(raw.get('id') or f'REF-{index+1:03d}')[:30]
        record = {'id': ident, 'action': 'update' if ident in stored else 'create',
                  'image': 'url_only' if raw.get('url') else 'no_image', 'requirement_ids': []}
        if index in images:
            image = images[index]
            report['embedded_detected'] += 1
            report[image['status']+'_images'] += 1
            record['image'] = image['status']
            if 'error' in image:
                record['reason'] = image['error']
                errors.append(f"/references/{index}/image_data ({ident}): {image['error']}")
        else:
            asset = existing_upload(existing['id'], stored[ident].get('filename')) if ident in stored else None
            if asset is not None and asset.is_file():
                record['image'] = 'kept'
            elif raw.get('image_status') == 'attached' or raw.get('availability') == 'attached':
                report['missing_assets'] += 1
                record.update(image='missing', reason='attachment declared but no image bytes were supplied')
        report['records'].append(record)
    return report, errors


def set_reference_relationships(report, project):
    by_id = {row['id']: row for row in project['references']}
    for record in report['records']:
        record['requirement_ids'] = by_id[record['id']]['related_requirements']
    report['relationships'] = sum(len(row['requirement_ids']) for row in report['records'])


def import_preview(payload, existing=None):
    if not isinstance(payload, dict):
        raise ValueError('/: expected an object')
    version=payload.get('schema_version')
    if version not in VERSIONS:
        raise ValueError('/schema_version: supported versions are 1.0 through 1.7')
    report, image_errors = reference_import_preview(payload, existing)
    if version==VERSION:
        issues=validate_authored(payload,existing)
        if issues:
            return {'errors':image_errors+issues, 'reference_import':report}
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
                if 'id' in item or version in ('1.6',VERSION) or existing is not None:
                    errors.append(f'{path}/id: expected a nonempty identifier')
            elif ident.strip() in ids[kind]:
                errors.append(f'{path}/id: duplicate {ident}')
            else:
                ids[kind].add(ident.strip())
    if errors:
        return {'errors': errors+image_errors, 'reference_import':report}
    project = import_contract(payload,existing=existing)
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
    if errors or image_errors:
        return {'errors': errors+image_errors, 'reference_import':report}
    set_reference_relationships(report, project)
    references = [
        {'id': ref['id'], 'status': 'embedded' if raw.get('image_data') else
         'url_only' if ref.get('url') else 'unavailable'}
        for ref, raw in zip(project['references'], payload.get('references', []))
    ]
    result={'errors':[],'title':project['title'],'schema_version':version,
            'counts':{key:len(project[key]) for key in LINKS},'references':references,
            'reference_import':report}
    if version==VERSION:
        result['digest']=fingerprint(payload)
        result['opaque_extensions']=[key for key,entry in payload.get('extensions',{}).items()
                                     if not entry['required']]
    return result


def portable_contract(p,embed_images=False, *, version=None):
    version=version or p.get('_contract_schema','1.6')
    if version not in ('1.6',VERSION):
        raise ValueError('Choose Schema 1.6 or 1.7')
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
    result={'schema_version':version, 'tasks':p.get('tasks',[]), 'bank':norm_bank(p), 'project':{k:p.get(k,'') for k in ('title','summary','audience','goals','non_goals','technical','constraints')},
      'requirements':p.get('requirements',[]), 'screens':p.get('screens',[]),'journeys':p.get('journeys',[]),
      'references':refs,
      **{key:p.get(key,'') for key in ('design_system','architecture','workflow','conflicts','notes')}}
    if version==VERSION:
        result.update({key:deepcopy(p[key]) for key in FIELDS if key in p})
        for key,original in p.get('_portable_lists',{}).items():
            if '\n'.join(original)==result['project'][key]:
                result['project'][key]=deepcopy(original)
        result['journeys']=[{**row,'actual':'','status':row['status'] if row['status'] in
                             ('not_run','unverified') else 'unverified'} for row in result['journeys']]
        result['tasks']=[{**row,'evidence':'','status':'todo' if row['status']=='done' else row['status']}
                         for row in result['tasks']]
    return result


def compatibility_losses(project):
    return [f'/{key}' for key in FIELDS if key in project and
            (key!='decisions' or project.get('_contract_schema')==VERSION)]


# Include contract content and asset pointers, excluding mutable workbench metadata.
