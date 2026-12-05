"""HTTP endpoints for workspace."""

import json

from ..bank import DEFAULT_SKILLS, role_items
from ..settings import ROOT, STATIC, STATIC_FILES

def get_bank_catalog(request, _match):
    return request.send(200,{'roles':role_items(),'skills':DEFAULT_SKILLS,'catalog_note':'Curated starter roles; import an external catalog separately for the full 200-agent collection. No external downloads or scripts are executed.'})


def get_bank_playbook(request, _match):
    f=ROOT/'base_documentation.md'
    return request.send(200,{'available':f.is_file(),'text':f.read_text('utf-8') if f.is_file() else ''})


def get_template(request, _match):
    return request.send(200,json.loads((ROOT/'template_v0.9.json').read_text('utf-8')))


def get_extraction_kit(request, _match):
    template=json.loads((ROOT/'template_v0.9.json').read_text('utf-8'))
    prompt=(ROOT/'AI_EXTRACTION_PROMPT.md').read_text('utf-8')
    return request.send(200,{'schema_version':'1.6','template':template,
        'available_skills':[{k:v for k,v in x.items() if k in ('id','name','category','description','content')} for x in DEFAULT_SKILLS],
        'available_roles':role_items(),
        'instructions':prompt,
        'important':'Only select relevant entries, do not invent identifiers or treat recommendations as user approvals. Complete screens and journeys where evidence supports them.'})


def serve_static(request, path):
    if path in ('/','/index.html'): path='/index.html'
    asset=STATIC_FILES.get(path)
    if asset is None:
        return request.send(404,{'error':'Not found'})
    filename, media_type=asset
    return request.send_file(STATIC/filename,media_type)


GET = (
    ('/api/bank/catalog', get_bank_catalog),
    ('/api/bank/playbook', get_bank_playbook),
    ('/api/template', get_template),
    ('/api/extraction-kit', get_extraction_kit),
)

POST = (
    ('/api/bank/catalog', get_bank_catalog),
    ('/api/bank/playbook', get_bank_playbook),
)
