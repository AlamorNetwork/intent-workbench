"""HTTP endpoints for workspace."""

import json
from urllib.parse import parse_qs, urlparse

from ..bank import EDITABLE_DOCS, role_items, skill_items
from ..extraction_catalog import KIT_VERSION, capability_rows
from ..handoff_profiles import TARGETS, profile
from ..portable_schema import VERSION, specification
from ..settings import ROOT, STATIC, STATIC_FILES

def get_bank_catalog(request, _match):
    return request.send(200,{'roles':role_items(),'skills':skill_items(),
        'catalog_note':'Bundled advisory roles and skill instructions. Select the entries relevant to the project.'})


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


def _example():
    return json.loads((ROOT/'docs'/'schema-1.7-example.json').read_text('utf-8'))


def get_example(request, _match):
    return request.send(200,_example())


def get_extraction_kit(request, _match):
    version=parse_qs(urlparse(request.path).query).get('schema_version',['1.6'])[0]
    return request.send(200,extraction_kit(version))


def extraction_kit(version):
    template=_template(version)
    name='AI_EXTRACTION_PROMPT_1.7.md' if version==VERSION else 'AI_EXTRACTION_PROMPT.md'
    legacy=version!=VERSION
    kit={'schema_version':version,'template':template,
        'available_skills':skill_items(legacy=legacy),
        'available_roles':role_items(legacy=legacy),
        'instructions':(ROOT/name).read_text('utf-8'),
        'important':'Only select relevant entries, do not invent identifiers or treat recommendations as user approvals. Complete screens and journeys where evidence supports them.'}
    if version==VERSION:
        schema=specification()
        kit.update({
            'kit_version':KIT_VERSION,
            'schema_endpoint':f'/api/schema/{VERSION}',
            'schema':schema,
            'example':_example(),
            'bank_documents':sorted(EDITABLE_DOCS),
            'bank_limits':{name:schema['$defs']['bank']['properties'][name]['maxItems']
                           for name in ('skills','roles')},
            'available_capabilities':capability_rows(),
            'handoff_profiles':{name:profile(name) for name in TARGETS},
            'authored_handoff_preferences':schema['$defs']['handoff_preferences']['properties']['profile']['enum'],
        })
    return kit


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
    ('/api/example/1[.]7', get_example),
)

POST = (
    ('/api/bank/catalog', get_bank_catalog),
    ('/api/bank/playbook', get_bank_playbook),
)
