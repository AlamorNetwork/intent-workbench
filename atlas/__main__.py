"""CLI for building and checking portable engineering sidecars."""
import argparse
import json
import sys

from .catalog import BUILTIN, load_catalog, load_json, neighbors, review_update, search
from .engine import build_engineering_contract, compare, decide, handoff, validate_engineering_contract
from .mcp import serve_stdio
from .validation import evaluate_policies, validate_artifacts


def main(argv=None):
    parser=argparse.ArgumentParser(prog='python -m atlas')
    parser.add_argument('--catalog',default=BUILTIN,help='Path to a pinned JSON knowledge snapshot')
    commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('validate-catalog')
    query=commands.add_parser('search')
    query.add_argument('query',nargs='?',default='')
    query.add_argument('--kind')
    graph=commands.add_parser('neighbors')
    graph.add_argument('id')
    for name in ('analyze','export'):
        action=commands.add_parser(name)
        action.add_argument('intent')
        action.add_argument('--profile')
        action.add_argument('--format',choices=('json','markdown'),default='json')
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
    commands.add_parser('mcp')
    options=parser.parse_args(argv)
    try:
        command=options.command
        if command=='mcp':
            serve_stdio()
            return 0
        catalog=load_catalog(options.catalog) if command in {
            'validate-catalog','search','neighbors','analyze','export','review-catalog-update'
        } else None
        if command=='validate-catalog':
            result={'valid':True,'version':catalog['version'],'records':len(catalog['records'])}
        elif command=='search':
            result=search(catalog,options.query,options.kind)
        elif command=='neighbors':
            result=neighbors(catalog,options.id)
        elif command in ('analyze','export'):
            profile=load_json(options.profile) if options.profile else None
            result=validate_engineering_contract(build_engineering_contract(load_json(options.intent),profile,catalog))
        elif command=='compare':
            result=compare(load_json(options.before),load_json(options.after))
        elif command=='decide':
            result=decide(load_json(options.contract),options.id,options.state,options.reason)
        elif command=='handoff':
            result=handoff(load_json(options.contract))
        elif command=='review-catalog-update':
            result=review_update(catalog,load_catalog(options.candidate))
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
    except (OSError,ValueError,TypeError,KeyError,RecursionError) as error:
        print(json.dumps({'error':str(error)},ensure_ascii=True),file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(main())
