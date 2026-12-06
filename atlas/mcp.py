"""Read-only MCP tools over stdio. No server-side path arguments."""
import json
import sqlite3
import sys

from .catalog import load_catalog, require, search, strict_json
from .engine import build_engineering_contract
from .validation import evaluate_policies, validate_artifacts
from .vault_cli import freshness
from .vault_search import resolve_citation, search_passages

PROTOCOL='2025-06-18'
TOOL_INPUTS={
    'atlas_search':{'query':{'type':'string'},'kind':{'type':'string'}},
    'atlas_analyze':{'intent':{'type':'object'},'profile':{'type':'object'}},
    'atlas_validate':{'contract':{'type':'object'},'artifacts':{'type':'array'},'evidence':{'type':'array'}},
}
REQUIRED={'atlas_search':[],'atlas_analyze':['intent'],'atlas_validate':['contract']}
VAULT_TOOLS={
    'atlas_vault_search': ('Search pinned public documentation.', {
        'query':{'type':'string','maxLength':500}, 'pack':{'type':'string'},
        'snapshot':{'type':'string'}, 'language':{'type':'string'}, 'domain':{'type':'string'},
        'version':{'type':'string'},
    }, ['query']),
    'atlas_vault_resolve': ('Read a pinned public source section.', {
        field:{'type':'string'} for field in ('snapshot','source_id','version','locator','source_sha256')
    }, ['snapshot','source_id','version','locator','source_sha256']),
    'atlas_vault_freshness': ('Report offline review age for public sources in a pack.', {
        'snapshot':{'type':'string'}, 'pack':{'type':'string'},
    }, []),
    'atlas_vault_integrity': ('Check pinned public documents and passages against their checksums.', {
        'snapshot':{'type':'string'}, 'pack':{'type':'string'},
    }, []),
}


def tools(vault=None):
    result = [{'name':name,'description':{
                 'atlas_search':'Find knowledge metadata from the bundled snapshot.',
                 'atlas_analyze':'Generate advisory engineering decisions from a supplied Workbench contract.',
                 'atlas_validate':'Check supplied artifact syntax and acceptance evidence without running code.'
             }[name],
             'inputSchema':{'type':'object','properties':properties,'required':REQUIRED[name],
                            'additionalProperties':False}}
            for name,properties in TOOL_INPUTS.items()]
    if vault is not None:
        result.extend({'name':name,'description':description,'inputSchema':{
            'type':'object','properties':properties,'required':required,'additionalProperties':False}}
            for name,(description,properties,required) in VAULT_TOOLS.items())
    return result


def call_tool(name,arguments,vault=None):
    if isinstance(name,str) and name in VAULT_TOOLS and vault is not None:
        _, properties, required = VAULT_TOOLS[name]
        require(isinstance(arguments,dict) and set(required)<=arguments.keys()<=properties.keys()
                and all(isinstance(value,str) and 0<len(value)<=500 for value in arguments.values()),
                'Invalid vault tool arguments')
        if name=='atlas_vault_search':
            return search_passages(vault,**arguments,public_only=True)
        if name=='atlas_vault_resolve':
            return resolve_citation(vault,arguments,public_only=True)
        pin=vault.snapshot(**arguments)
        public=[source for source in pin['sources'] if source['visibility']=='public']
        if name=='atlas_vault_integrity':
            verified=sum(1 for _ in vault.documents(pin,public))
            return {'snapshot':pin['id'],'public_sources_checked':verified,'checksum_consistent':True}
        return freshness({**pin,'sources':public})
    require(isinstance(name,str) and name in TOOL_INPUTS and isinstance(arguments,dict)
            and set(arguments)<=TOOL_INPUTS[name].keys() and set(REQUIRED[name])<=arguments.keys(),
            'Invalid tool or arguments')
    if name=='atlas_search':
        query=arguments.get('query','')
        kind=arguments.get('kind')
        require(isinstance(query,str) and len(query)<=500 and (kind is None or isinstance(kind,str)),'Invalid search')
        catalog=load_catalog()
        return {'version':catalog['version'],'records':search(catalog,query,kind)}
    if name=='atlas_analyze':
        return build_engineering_contract(arguments['intent'],arguments.get('profile'))
    contract=arguments['contract']
    return {'artifacts':validate_artifacts(contract,arguments.get('artifacts',[])),
            'policies':evaluate_policies(contract,arguments.get('evidence',[]))}


def process(message,vault=None):
    if not isinstance(message,dict) or message.get('jsonrpc')!='2.0' or not isinstance(message.get('method'),str):
        return {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid request'}}
    if 'id' not in message:
        return None
    response={'jsonrpc':'2.0','id':message['id']}
    method=message['method']
    params=message.get('params',{})
    try:
        require(isinstance(params,dict),'Invalid parameters')
        if method=='initialize':
            result={'protocolVersion':PROTOCOL,'capabilities':{'tools':{}},
                    'serverInfo':{'name':'engineering-atlas','version':'0.1.0'}}
        elif method=='ping':
            result={}
        elif method=='tools/list':
            result={'tools':tools(vault)}
        elif method=='tools/call':
            try:
                data=call_tool(params.get('name'),params.get('arguments',{}),vault)
                result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}]}
            except (OSError,ValueError,TypeError,KeyError,RecursionError,sqlite3.Error):
                result={'isError':True,'content':[{'type':'text','text':'Invalid Atlas tool input'}]}
        else:
            return dict(response,error={'code':-32601,'message':'Method not found'})
    except ValueError:
        return dict(response,error={'code':-32602,'message':'Invalid parameters'})
    return dict(response,result=result)


def serve_stdio(source=None,target=None,*,vault=None):
    source=sys.stdin.buffer if source is None else source
    target=sys.stdout.buffer if target is None else target
    limit=2*1024*1024
    while (line:=source.readline(limit+1)):
        if len(line)>limit:
            while line and not line.endswith(b'\n'):
                line=source.readline(limit+1)
            response={'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Request too large'}}
        else:
            try:
                response=process(strict_json(line.decode('utf-8')),vault)
            except (UnicodeDecodeError,ValueError,RecursionError):
                response={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        if response is not None:
            target.write((json.dumps(response,ensure_ascii=False)+'\n').encode('utf-8'))
            target.flush()
