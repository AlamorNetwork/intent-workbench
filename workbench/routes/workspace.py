"""HTTP endpoints for workspace."""

import json
from urllib.parse import parse_qs, urlparse

from ..bank import DEFAULT_SKILLS, role_items
from ..portable_schema import VERSION, specification
from ..settings import ROOT, STATIC, STATIC_FILES

def get_bank_catalog(request, _match):
    return request.send(200,{'roles':role_items(),'skills':DEFAULT_SKILLS,'catalog_note':'Curated starter roles; import an external catalog separately for the full 200-agent collection. No external downloads or scripts are executed.'})


def get_bank_playbook(request, _match):
    f=ROOT/'base_documentation.md'
    return request.send(200,{'available':f.is_file(),'text':f.read_text('utf-8') if f.is_file() else ''})


def get_template(request, _match):
    version=parse_qs(urlparse(request.path).query).get('schema_version',['1.6'])[0]
    return request.send(200,_template(version))


def _template(version):
    paths={'1.6':'template_v0.9.json',VERSION:'template_v1.7.json'}
    if version not in paths:
        raise ValueError('Choose Schema 1.6 or 1.7')
    return json.loads((ROOT/paths[version]).read_text('utf-8'))


def get_extraction_kit(request, _match):
    version=parse_qs(urlparse(request.path).query).get('schema_version',['1.6'])[0]
    template=_template(version)
    name='AI_EXTRACTION_PROMPT_1.7.md' if version==VERSION else 'AI_EXTRACTION_PROMPT.md'
    prompt=(ROOT/name).read_text('utf-8')
    return request.send(200,{'schema_version':version,'template':template,
        'available_skills':[{k:v for k,v in x.items() if k in ('id','name','category','description','content')} for x in DEFAULT_SKILLS],
        'available_roles':role_items(),
        'instructions':prompt,
        'important':'Only select relevant entries, do not invent identifiers or treat recommendations as user approvals. Complete screens and journeys where evidence supports them.'})


def get_portable_schema(request, _match):
    return request.send(200,specification())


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
    ('/api/schema/1[.]7', get_portable_schema),
)

POST = (
    ('/api/bank/catalog', get_bank_catalog),
    ('/api/bank/playbook', get_bank_playbook),
)
