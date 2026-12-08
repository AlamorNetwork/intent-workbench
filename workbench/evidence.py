"""Evidence parsing, matching, filtering, and export."""

import csv
import base64
import binascii
import hashlib
import io
import json
import re
from datetime import datetime, timezone

from atlas.catalog import strict_json

from .common import escape_md

EVIDENCE_STATUSES = ('pass','fail','blocked','not_run','unverified')
EVIDENCE_FIELDS = ('requirement_id','journey_id','task_id','status','timestamp',
                   'source','tester','type','description','artifact')
MAX_EVIDENCE = 2*1024*1024
ARTIFACT_METADATA = ('test_id','revision','producer','sha256','scope','method','content_base64')


def verify_artifact(metadata, row):
    if not isinstance(metadata, dict) or set(metadata) != set(ARTIFACT_METADATA):
        raise ValueError('artifact metadata must identify test, revision, producer, digest, scope and method')
    if any(not isinstance(value, str) or not value.strip() for value in metadata.values()):
        raise ValueError('artifact metadata fields must be nonempty text')
    if (any(len(metadata[key]) > 200 for key in ARTIFACT_METADATA if key != 'content_base64')
            or not re.fullmatch(r'[0-9a-f]{64}', metadata['sha256'])):
        raise ValueError('invalid artifact metadata or SHA-256')
    try:
        raw = base64.b64decode(metadata['content_base64'], validate=True)
    except binascii.Error:
        raise ValueError('artifact content must use valid base64') from None
    if hashlib.sha256(raw).hexdigest() != metadata['sha256']:
        raise ValueError('artifact digest mismatch')
    verified = {key: metadata[key] for key in ARTIFACT_METADATA if key != 'content_base64'}
    if metadata['method'] == 'workbench-result-v1':
        try:
            artifact = strict_json(raw.decode('utf-8'))
        except (ValueError, RecursionError):
            raise ValueError('structured result must be UTF-8 JSON') from None
        binding = {key: metadata[key] for key in ('test_id','revision','producer','scope')}
        binding.update(status=row['status'], requirement_ids=row['requirement_ids'])
        if not isinstance(artifact, dict) or any(artifact.get(key) != value for key, value in binding.items()):
            raise ValueError('artifact result does not match the evidence record')
        verified['binding_checked'] = True
    return verified


def parse_evidence(project, format_name, text):
    if not isinstance(text,str) or len(text.encode('utf-8'))>MAX_EVIDENCE:
        raise ValueError('Evidence must be UTF-8 text under 2 MiB')
    text = text.removeprefix(chr(0xfeff))
    if format_name=='json':
        decoded = strict_json(text)
        records = decoded.get('evidence') if isinstance(decoded,dict) else decoded
    elif format_name=='csv':
        reader = csv.DictReader(io.StringIO(text,newline=''),strict=True)
        if (not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)) or
            any(key not in EVIDENCE_FIELDS for key in reader.fieldnames)):
            raise ValueError('Unknown, missing, or duplicate CSV headers')
        try:
            records = list(reader)
        except csv.Error:
            raise ValueError('Invalid evidence CSV') from None
    else:
        raise ValueError('Use a JSON or CSV report')
    if not isinstance(records,list) or not 1<=len(records)<=500:
        raise ValueError('/evidence: expected 1 to 500 records')
    requirements = {r['id'] for r in project['requirements']}
    journeys = {row['id']:row for row in project.get('journeys',[])}
    tasks = {row['id']:row for row in project.get('tasks',[])}
    output, errors, warnings = [], [], []
    for index, record in enumerate(records):
        path = f'/evidence/{index}'
        if (not isinstance(record,dict) or set(record) - {*EVIDENCE_FIELDS, 'artifact_metadata'}
            or any(not isinstance(value,str) or len(value)>4000 for key,value in record.items() if key != 'artifact_metadata')):
            errors.append(f'{path}: expected recognized text fields up to 4,000 characters')
            continue
        row = {key:record.get(key,'').strip() for key in EVIDENCE_FIELDS}
        rid, jid, tid = row['requirement_id'], row['journey_id'], row['task_id']
        if not rid and not jid:
            errors.append(path+': requirement_id or journey_id is required')
        for field, ident, known in [('requirement_id',rid,requirements),('journey_id',jid,journeys),('task_id',tid,tasks)]:
            if ident and ident not in known:
                errors.append(f'{path}/{field}: unknown ID {ident}')
        journey_reqs = set(journeys.get(jid,{}).get('related_requirements',[]))
        linked = ({rid} if rid else journey_reqs) & requirements
        if rid and jid in journeys and rid not in journey_reqs:
            errors.append(f'{path}/journey_id: journey is unrelated to {rid}')
        if tid in tasks and not linked.intersection(tasks[tid].get('requirement_ids',[])):
            errors.append(f'{path}/task_id: task and evidence have no common requirement')
        if row['status'] not in EVIDENCE_STATUSES:
            errors.append(path+'/status: unknown status')
        if not (row['source'] or row['tester']):
            errors.append(path+'/source: source or tester is required')
        try:
            stamp = datetime.fromisoformat(row['timestamp'].replace('Z','+00:00'))
            if stamp.tzinfo is None:
                raise ValueError('Offset required')
            row['timestamp'] = stamp.astimezone(timezone.utc).isoformat()
        except (ValueError,OverflowError):
            errors.append(path+'/timestamp: use ISO 8601 with an explicit timezone')
        if not (row['description'] or row['artifact']):
            errors.append(path+'/description: evidence needs a description or artifact reference')
        if row['status'] in ('pass','fail') and not row['description']:
            warnings.append(f'{path}: artifact without an observed result; coverage marks this unverified')
        if jid in journeys and journeys[jid].get('status') in ('pass','fail') and (
            row['status'] in ('pass','fail') and row['status']!=journeys[jid]['status']
        ):
            warnings.append(f'{path}: result conflicts with current journey status')
        if jid and not linked:
            warnings.append(f'{path}: journey has no current requirement mapping')
        row['requirement_ids'] = sorted(linked)
        if 'artifact_metadata' in record:
            try:
                row['artifact_metadata'] = verify_artifact(record['artifact_metadata'], row)
            except ValueError as error:
                errors.append(f'{path}/artifact_metadata: {error}')
        row['task_ids'] = [tid] if tid else sorted(key for key,task in tasks.items()
                                                  if linked.intersection(task.get('requirement_ids',[])))
        output.append(row)
    return {'errors':errors,'warnings':warnings,'rows':output,'version':project['version']}


def evidence_report(project, filters):
    req_index = {row['id']:row for row in project['requirements']}
    by_requirement = {ident:[] for ident in req_index}
    rows = []
    for batch in project.get('_evidence',[]):
        for original in batch['rows']:
            row = dict(original, batch=batch['id'], imported_at=batch['timestamp'],
                       contract_version=batch['version'])
            row['reported_status'] = row['status']
            metadata = row.get('artifact_metadata')
            row['verification_state'] = 'claimed'
            if metadata:
                same_revision = not filters.get('revision') or filters['revision'] == metadata['revision']
                current = same_revision and batch['version'] == project['version']
                if current:
                    row['verification_state'] = 'binding_verified' if metadata.get('binding_checked') else 'integrity_verified'
                else:
                    row['verification_state'] = 'stale'
                    row['status'] = 'unverified'
            if row['status'] in ('pass','fail') and not row['description']:
                row['status'] = 'unverified'
            rows.append(row)
            for ident in row['requirement_ids']:
                if ident in req_index:
                    by_requirement[ident].append(row['status'])
    coverage = []
    for ident, statuses in by_requirement.items():
        coverage.append({'requirement_id':ident,'title':req_index[ident]['title'],
                         **{status:statuses.count(status) for status in EVIDENCE_STATUSES},
                         'coverage': ('conflicting' if 'pass' in statuses and 'fail' in statuses else
                                      'reported' if 'pass' in statuses or 'fail' in statuses else 'unverified')})
        if not statuses:
            rows.append({'requirement_id':ident,'requirement_ids':[ident],'status':'unverified'})
    def matches(row):
        return (not filters.get('requirement_id') or filters['requirement_id'] in row['requirement_ids']) and all(
            str(filters.get(key,'')).casefold() in row.get(key,'').casefold()
            for key in ('source','type','timestamp')
        ) and (not filters.get('status') or filters['status']==row['status'])
    return {'rows':[row for row in rows if matches(row)],'coverage':coverage,
            'batches':[{key:batch[key] for key in ('id','timestamp','version')} for batch in project.get('_evidence',[])]}


def evidence_export(report, format_name):
    fields = ('requirement_ids','journey_id','task_ids','status','reported_status','timestamp','source','tester',
              'type','description','artifact','contract_version')
    def cell(row,key):
        value = row.get(key,'')
        return ', '.join(value) if isinstance(value,list) else str(value)
    if format_name=='csv':
        stream = io.StringIO(newline='')
        writer = csv.writer(stream)
        writer.writerow(fields)
        for row in report['rows']:
            values = [cell(row,key) for key in fields]
            writer.writerow(["'"+v if v.lstrip().startswith(('=','+','-','@')) or v.startswith(('\t','\r','\n')) else v for v in values])
        return stream.getvalue()
    if format_name=='md':
        lines = ['# Acceptance coverage', '', 'Imported results are attributed to their source.', '',
                 '| Requirement | Status | Source | Timestamp | Type |', '| --- | --- | --- | --- | --- |']
        for row in report['rows']:
            keys = ('requirement_ids','status','source','timestamp','type')
            entries = [escape_md(cell(row,k)).replace('\n',' ').replace('\r',' ').replace('<','&lt;').replace('>','&gt;') for k in keys]
            lines.append('| '+' | '.join(entries)+' |')
        return '\n'.join(lines)+'\n'
    raise ValueError('Unknown report format')
