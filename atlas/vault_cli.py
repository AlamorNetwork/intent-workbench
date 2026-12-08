"""Local operator interface for the Atlas knowledge vault."""

import base64
from datetime import date
from io import BytesIO
import os
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

from .catalog import canonical, load_json, require, workspace_file
from .vault import MAX_DOCUMENT, MAX_PACK, Vault, fingerprint, source_manifest
from .vault_acquire import acquire
from .vault_benchmark import measure_search
from .vault_bundle import export_bundle, import_bundle
from .vault_docset import read_docset
from .vault_documents import normalize
from .vault_model import LocalModel
from .vault_review import coverage, evaluate_retrieval
from .vault_search import resolve_citation, search_passages


def register(commands):
    parser = commands.add_parser('vault', help='Manage and query pinned documentation')
    parser.add_argument('--db', default='data/atlas-vault.sqlite3')
    actions = parser.add_subparsers(dest='vault_action', required=True)
    for action in ('packs', 'stats', 'inventory', 'clear-embeddings', 'coverage'):
        actions.add_parser(action)
    evaluation = actions.add_parser('evaluate', help='Evaluate retrieval against pinned passage labels')
    evaluation.add_argument('dataset')
    evaluation.add_argument('--limit', type=int, default=5)
    register_model(evaluation)
    starters=actions.add_parser('starters',help='List pinned starter packs and download sizes')
    starters.add_argument('--language')
    preview=actions.add_parser('preview-starter',help='Inspect requirements and source pins without acquiring them')
    preview.add_argument('pack')
    starter=actions.add_parser('install-starter',help='Install one selected starter pack')
    starter.add_argument('pack')
    source=starter.add_mutually_exclusive_group()
    source.add_argument('--online',action='store_true')
    source.add_argument('--media',help='Local directory containing originals named by their SHA-256')
    install = actions.add_parser('install')
    install.add_argument('manifest')
    install.add_argument('--online', action='store_true')
    for action in ('export', 'search', 'freshness', 'benchmark'):
        command = actions.add_parser(action)
        command.add_argument('--pack', default='core')
        command.add_argument('--snapshot')
        if action == 'export':
            command.add_argument('--out')
            command.add_argument('--signed', action='store_true')
        if action == 'benchmark':
            command.add_argument('query')
            command.add_argument('--repetitions',type=int,default=30)
        if action == 'search':
            command.add_argument('query')
            for field in ('language', 'version', 'domain'):
                command.add_argument('--' + field)
            command.add_argument('--limit', type=int, default=8)
            command.add_argument('--budget', type=int, default=8000)
            register_model(command)
    imported = actions.add_parser('import')
    imported.add_argument('bundle')
    imported.add_argument('--signed', action='store_true')
    actions.add_parser('resolve').add_argument('citation')
    actions.add_parser('rollback').add_argument('id')
    actions.add_parser('uninstall').add_argument('pack')


def register_model(parser):
    parser.add_argument('--local-endpoint')
    parser.add_argument('--model')
    parser.add_argument('--model-version')
    parser.add_argument('--model-license')


def local_model(options):
    if not any((options.local_endpoint,options.model,options.model_version,options.model_license)):
        return None
    require(all((options.local_endpoint,options.model,options.model_version,options.model_license)),
            'Local model use requires endpoint, model, model version and model license')
    return LocalModel(options.local_endpoint,options.model,options.model_version,options.model_license)


def _install(vault, path, online):
    spec = load_json(path)
    return _install_spec(vault,spec,workspace_file(path).parent,online)


def _originals(vault,parent,entry,online):
    manifest=source_manifest(entry['manifest'])
    if 'archive' in entry:
        require('path' not in entry and 'sha256' in manifest, 'An archive member needs its own pinned checksum')
        original = _zip_source(parent, entry['archive'])
    elif 'path' in entry:
        source=workspace_file(entry['path'],workspace=parent)
        if source.is_dir() and manifest['format']=='docset':
            require('sha256' not in manifest,'Pin native DocSet pages individually to verify their checksums')
            yield from read_docset(source,manifest)
            return
        with source.open('rb') as stream:
            original=stream.read(MAX_DOCUMENT+1)
        require(len(original)<=MAX_DOCUMENT,'Original document exceeds the size limit')
    else:
        original=acquire(manifest,vault.path.parent/'atlas-cache',online=online)
    yield manifest,original


def _zip_source(parent, descriptor):
    require(isinstance(descriptor, dict) and set(descriptor) == {'path', 'member', 'sha256'}
            and all(isinstance(value, str) for value in descriptor.values()), 'Invalid archive descriptor')
    member = descriptor['member']
    parts = PurePosixPath(member).parts
    require(member and not member.startswith('/') and not any(part in ('..', '.') for part in parts)
            and '\\' not in member and ':' not in member,
            'Invalid archive member path')
    with workspace_file(descriptor['path'], workspace=parent).open('rb') as stream:
        payload = stream.read(MAX_PACK + 1)
    require(len(payload) <= MAX_PACK and fingerprint(payload) == descriptor['sha256'], 'Archive size or checksum mismatch')
    try:
        with ZipFile(BytesIO(payload)) as archive:
            matches = [item for item in archive.infolist() if item.filename == member]
            require(len(matches) == 1, 'Archive member must exist exactly once')
            item = matches[0]
            require(not item.is_dir() and not item.flag_bits & 1 and (item.external_attr >> 28) != 0xA
                    and item.file_size <= MAX_DOCUMENT, 'Unsafe archive member')
            with archive.open(item) as source:
                result = source.read(MAX_DOCUMENT + 1)
            require(len(result) <= MAX_DOCUMENT, 'Archive member is too large')
            return result
    except (BadZipFile, NotImplementedError):
        raise ValueError('Invalid or unsupported ZIP archive') from None


def _install_spec(vault, spec, parent, online):
    entries = spec.get('sources')
    require(isinstance(entries, list) and 0 < len(entries) <= 250, 'Invalid source list')
    sources = []
    total = 0
    originals=(item for entry in entries for item in _originals(vault,parent,entry,online))
    for manifest,original in originals:
        total += len(original)
        require(len(sources)<250 and total<=MAX_PACK,'Pack exceeds its acquisition limit')
        try:
            document = normalize(manifest, original)
        except ValueError as error:
            quarantine = vault.path.parent / 'atlas-quarantine'
            quarantine.mkdir(parents=True, exist_ok=True)
            sha256 = fingerprint(original)
            record = {'source': manifest['id'], 'format': manifest['format'], 'sha256': sha256}
            workspace_file(sha256 + '.json', workspace=quarantine).write_text(canonical(record), encoding='utf-8')
            raise ValueError(f"{manifest['id']}: document rejected and logged in quarantine") from error
        sources.append(document)
    return vault.install(spec['pack'], spec['version'], sources, dependencies=spec.get('dependencies'))


def _key(options):
    if not options.signed:
        return None
    encoded = os.getenv('ATLAS_PACK_VERIFY_KEY', '')
    try:
        key = base64.b64decode(encoded, validate=True)
    except ValueError as error:
        raise ValueError('Invalid ATLAS_PACK_VERIFY_KEY encoding') from error
    require(len(key) >= 32, 'Set ATLAS_PACK_VERIFY_KEY to a base64-encoded key of at least 32 bytes')
    return key


def execute(options):
    vault = Vault(workspace_file(options.db))
    action = options.vault_action
    if action == 'install':
        return _install(vault, options.manifest, options.online)
    if action in ('starters','preview-starter','install-starter'):
        catalog=load_json('starter_packs.json',workspace=os.path.dirname(__file__))
        if action=='starters':
            return [{
                'pack':spec['pack'],'version':spec['version'],'family':spec['family'],
                'languages':spec['languages'],'dependencies':spec['dependencies'],
                'download_bytes':sum(item['bytes'] for item in spec['sources']),
                'portable':all(item['manifest']['permissions']['redistribute'] for item in spec['sources']),
            } for spec in catalog if not options.language or options.language in spec['languages']]
        selected=next((spec for spec in catalog if spec['pack']==options.pack),None)
        require(selected is not None,'Unknown starter pack; run atlas vault starters')
        if action=='preview-starter':
            installed={pin['pack']:pin for pin in vault.packs()}
            current=installed.get(selected['pack'])
            return {**selected, 'active_snapshot': current['id'] if current else None,
                    'dependencies_ready': all(installed.get(pack,{}).get('version')==version
                                              for pack,version in selected['dependencies'].items()),
                    'online_available': online_allowed()}
        if options.media:
            media=workspace_file(options.media)
            require(media.is_dir(),'Starter media directory is missing')
            local={**selected,'sources':[{**item,'path':item['manifest']['sha256']}
                                        for item in selected['sources']]}
            return _install_spec(vault,local,media,False)
        return _install_spec(vault,selected,None,options.online)
    if action == 'packs':
        return vault.packs()
    if action == 'stats':
        return vault.stats()
    if action == 'clear-embeddings':
        return {'removed_embeddings':vault.clear_embeddings()}
    if action == 'inventory':
        return load_json('reference_sources.json', workspace=os.path.dirname(__file__))
    if action == 'coverage':
        return coverage(vault)
    if action == 'evaluate':
        return evaluate_retrieval(vault, load_json(options.dataset), limit=options.limit, model=local_model(options))
    if action == 'search':
        return search_passages(vault, options.query, pack=options.pack, snapshot=options.snapshot,
                               language=options.language, version=options.version, domain=options.domain,
                               limit=options.limit, budget=options.budget,
                               model=local_model(options),public_only=bool(options.local_endpoint))
    if action == 'benchmark':
        return measure_search(vault,options.query,pack=options.pack,snapshot=options.snapshot,
                              repetitions=options.repetitions)
    if action == 'resolve':
        return resolve_citation(vault, load_json(options.citation))
    if action == 'rollback':
        vault.activate(options.id)
        return {'active':options.id}
    if action == 'uninstall':
        vault.uninstall(options.pack)
        return {'removed': options.pack}
    if action == 'import':
        return import_bundle(vault, load_json(options.bundle, limit=120 * 1024 * 1024), key=_key(options))
    if action == 'export':
        bundle = export_bundle(vault, options.snapshot, pack=options.pack, key=_key(options))
        if options.out:
            with workspace_file(options.out).open('xb') as stream:
                stream.write(canonical(bundle).encode('utf-8'))
            return {'snapshot': bundle['snapshot']['id'], 'output': options.out}
        return bundle
    return freshness(vault.snapshot(options.snapshot, pack=options.pack))


def freshness(snapshot, today=None):
    today = today or date.today()
    sources = []
    for source in snapshot['sources']:
        verified = source.get('verified_on')
        expiry = source.get('stale_after_days')
        state = 'unknown'
        age = None
        if isinstance(verified, str) and type(expiry) is int and 0 < expiry <= 3650:
            try:
                age = (today - date.fromisoformat(verified)).days
            except ValueError:
                pass
            if age is not None and age >= 0:
                state = 'stale' if age > expiry else 'within-review-window'
        sources.append({'id':source['id'],'status':state,'verified_on':verified,'age_days':age,
                        'acquired_on':source.get('acquired_on'),'stale_after_days':expiry,'eol':source.get('eol')})
    return {'snapshot': snapshot['id'], 'sources': sources}
