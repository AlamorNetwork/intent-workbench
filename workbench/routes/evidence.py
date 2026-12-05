"""HTTP endpoints for evidence."""

import hashlib
import json
import uuid
from urllib.parse import parse_qs, urlparse

from ..common import utc
from ..evidence import MAX_EVIDENCE, evidence_export, evidence_report, parse_evidence
from ..storage import MUTATIONS, read_project, save_project

def get_evidence(request, match):
    p=read_project(match.group(1))
    filters={key:values[0] for key,values in parse_qs(urlparse(request.path).query).items()}
    report=evidence_report(p,filters)
    format_name=filters.get('format','json')
    if format_name=='json':
        return request.send(200,report)
    return request.send_bytes(evidence_export(report,format_name).encode('utf-8'),
                           'text/plain; charset=utf-8',
                           {'Content-Disposition':'attachment'})


def update_evidence(request, evidence):
    data=request.json_body()
    if not isinstance(data,dict):
        raise ValueError('Expected evidence options object')
    with MUTATIONS:
        p=read_project(evidence.group(1))
        preview=parse_evidence(p,data.get('format'),data.get('text'))
        encoded=json.dumps([p['id'],preview],ensure_ascii=False,sort_keys=True).encode('utf-8')
        preview['digest']=hashlib.sha256(encoded).hexdigest()
        if evidence.group(2)=='preview':
            return request.send(200,preview)
        if (data.get('confirm') is not True or preview['errors'] or
            data.get('digest')!=preview['digest']):
            raise ValueError('Confirm a current, valid evidence preview first')
        batches=p.setdefault('_evidence',[])
        if any(batch['rows']==preview['rows'] for batch in batches):
            return request.send(200,{'count':len(preview['rows']),'duplicate':True})
        if len(batches)>=30 or len(json.dumps(batches,ensure_ascii=False).encode('utf-8'))+len(encoded)>12*MAX_EVIDENCE:
            raise ValueError('Project evidence storage limit reached')
        batches.append({'id':uuid.uuid4().hex,'timestamp':utc(),'digest':preview['digest'],
                        'version':p['version'],'rows':preview['rows']})
        save_project(p)
        return request.send(201,{'count':len(preview['rows'])})


GET = (
    ('/api/projects/([a-f0-9]{32})/evidence', get_evidence),
)

POST = (
    ('/api/projects/([a-f0-9]{32})/evidence/(preview|apply)', update_evidence),
)
