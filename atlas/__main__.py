"""CLI for building and checking portable engineering sidecars."""
import argparse
import json
import sqlite3
import sys

from .catalog import load_catalog, load_json, neighbors, review_update, runtime_compatibility, search, workspace_file
from .benchmark import compare_measurements, measure_analysis
from .engine import build_engineering_contract, compare, decide, handoff, validate_engineering_contract
from .facts import propose_facts
from .mcp import serve_stdio
from .pypi_source import stage_pypi
from .validation import evaluate_policies, validate_artifacts
from .vault import Vault
from .vault_acquire import online_allowed
from .vault_cli import execute as execute_vault, local_model, register as register_vault, register_model
from .vault_model import ModelUnavailable
from .vault_search import attach_evidence, search_passages


def main(argv=None):
    parser=argparse.ArgumentParser(prog='python -m atlas')
    parser.add_argument('--catalog',help='Path to a pinned knowledge snapshot inside the current directory')
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('validate-catalog')
    query=commands.add_parser('search')
    query.add_argument('query',nargs='?',default='')
    query.add_argument('--kind')
    graph=commands.add_parser('neighbors')
    graph.add_argument('id')
    compatibility=commands.add_parser('compatibility')
    compatibility.add_argument('component')
    compatibility.add_argument('runtime')
    compatibility.add_argument('--release')
    compatibility.add_argument('--python-version')
    facts=commands.add_parser('propose-facts')
    facts.add_argument('text_file')
    for name in ('analyze','export'):
        action=commands.add_parser(name)
        action.add_argument('intent')
        action.add_argument('--profile')
        action.add_argument('--format',choices=('json','markdown'),default='json')
        action.add_argument('--vault')
        action.add_argument('--vault-query')
        action.add_argument('--vault-pack',default='core')
        action.add_argument('--vault-snapshot')
        action.add_argument('--local-tools',action='store_true',help='Allow one read-only public passage request')
        register_model(action)
    difference=commands.add_parser('compare')
    difference.add_argument('before')
    difference.add_argument('after')
    approval=commands.add_parser('decide')
    approval.add_argument('contract')
    approval.add_argument('id')
    approval.add_argument('state',choices=('accepted','rejected','superseded'))
    approval.add_argument('--reason',required=True)
    delivery=commands.add_parser('handoff')
    delivery.add_argument('contract')
    validate=commands.add_parser('validate')
    validate.add_argument('contract')
    validate.add_argument('--artifacts')
    validate.add_argument('--evidence')
    validate.add_argument('--exceptions')
    update=commands.add_parser('review-catalog-update')
    update.add_argument('candidate')
    source=commands.add_parser('stage-pypi')
    source.add_argument('package')
    source.add_argument('version')
    source.add_argument('--format',choices=('review','catalog'),default='review')
    benchmark=commands.add_parser('benchmark')
    benchmark.add_argument('intent')
    benchmark.add_argument('--profile')
    benchmark.add_argument('--repetitions',type=int,default=30)
    benchmark_diff=commands.add_parser('compare-benchmarks')
    benchmark_diff.add_argument('before')
    benchmark_diff.add_argument('after')
    mcp=commands.add_parser('mcp')
    mcp.add_argument('--vault',help='Enable public read-only knowledge tools for this workspace vault')
    register_vault(commands)
    options=parser.parse_args(argv)
    try:
        command=options.command
        if command=='mcp':
            serve_stdio(vault=Vault(workspace_file(options.vault)) if options.vault else None)
            return 0
        catalog=load_catalog(options.catalog) if command in {
            'validate-catalog','search','neighbors','compatibility','analyze','export',
            'review-catalog-update','stage-pypi','benchmark'
        } else None
        if command=='vault':
            result=execute_vault(options)
        elif command=='validate-catalog':
            result={'valid':True,'version':catalog['version'],'records':len(catalog['records'])}
        elif command=='search':
            result=search(catalog,options.query,options.kind)
        elif command=='neighbors':
            result=neighbors(catalog,options.id)
        elif command=='compatibility':
            result=runtime_compatibility(catalog,options.component,options.runtime,
                                         release=options.release,python_version=options.python_version)
        elif command=='propose-facts':
            with workspace_file(options.text_file).open('rb') as stream:
                data=stream.read(40001)
            if len(data)>40000:
                raise ValueError('Fact input exceeds 40,000 bytes')
            result=propose_facts(data.decode('utf-8-sig'))
        elif command in ('analyze','export'):
            profile=load_json(options.profile) if options.profile else None
            result=validate_engineering_contract(build_engineering_contract(load_json(options.intent),profile,catalog))
            model=local_model(options)
            if options.local_tools and not model:
                raise ValueError('Local passage requests require an explicitly configured local model')
            if options.vault or options.vault_query or options.vault_snapshot or model:
                if not options.vault or not options.vault_query:
                    raise ValueError('Provide a local vault and query for offline evidence')
                vault=Vault(workspace_file(options.vault))
                retrieval=search_passages(vault,options.vault_query,pack=options.vault_pack,
                                          snapshot=options.vault_snapshot,public_only=True)
                attach_evidence(result,retrieval)
                if model:
                    try:
                        result['local_review']={'status':'advisory',**model.suggest(
                            result,retrieval,use_tools=options.local_tools)}
                    except ModelUnavailable as error:
                        result['local_review']={'status':'unavailable','reason':str(error)}
        elif command=='compare':
            result=compare(load_json(options.before),load_json(options.after))
        elif command=='decide':
            result=decide(load_json(options.contract),options.id,options.state,options.reason)
        elif command=='handoff':
            result=handoff(load_json(options.contract))
        elif command=='review-catalog-update':
            result=review_update(catalog,load_catalog(options.candidate))
        elif command=='stage-pypi':
            if not online_allowed():
                raise ValueError('Network acquisition is disabled')
            staged=stage_pypi(catalog,options.package,options.version)
            result=staged['candidate'] if options.format=='catalog' else staged
        elif command=='benchmark':
            profile=load_json(options.profile) if options.profile else None
            result=measure_analysis(load_json(options.intent),profile,catalog,options.repetitions)
        elif command=='compare-benchmarks':
            result=compare_measurements(load_json(options.before),load_json(options.after))
        else:
            contract=load_json(options.contract)
            result={'artifacts':validate_artifacts(contract,load_json(options.artifacts) if options.artifacts else []),
                    'policies':evaluate_policies(contract,load_json(options.evidence) if options.evidence else [],
                                                 load_json(options.exceptions) if options.exceptions else [])}
        output=json.dumps(result,ensure_ascii=True,indent=2)
        if command in ('analyze','export') and options.format=='markdown':
            fence='~'*4
            output=f'# Engineering contract\n\n{fence}json\n{output}\n{fence}'
        print(output)
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,sqlite3.Error) as error:
        print(json.dumps({'error':str(error)},ensure_ascii=True),file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
