"""Read-only MCP tools over stdio. No server-side path arguments."""
import json
import sys

from .catalog import load_catalog, require, search, strict_json
from .engine import build_engineering_contract
from .validation import evaluate_policies, validate_artifacts

PROTOCOL='2025-06-18'
TOOL_INPUTS={
    'atlas_search':{'query':{'type':'string'},'kind':{'type':'string'}},
    'atlas_analyze':{'intent':{'type':'object'},'profile':{'type':'object'}},
    'atlas_validate':{'contract':{'type':'object'},'artifacts':{'type':'array'},'evidence':{'type':'array'}},
}
REQUIRED={'atlas_search':[],'atlas_analyze':['intent'],'atlas_validate':['contract']}


def tools():
    return [{'name':name,'description':{
                 'atlas_search':'Find knowledge metadata from the bundled snapshot.',
                 'atlas_analyze':'Generate advisory engineering decisions from a supplied Workbench contract.',
                 'atlas_validate':'Check supplied artifact syntax and acceptance evidence without running code.'
             }[name],
             'inputSchema':{'type':'object','properties':properties,'required':REQUIRED[name],
                            'additionalProperties':False}}
            for name,properties in TOOL_INPUTS.items()]


def call_tool(name,arguments):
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


def process(message):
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
            result={'tools':tools()}
        elif method=='tools/call':
            try:
                data=call_tool(params.get('name'),params.get('arguments',{}))
                result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}]}
            except (ValueError,TypeError,KeyError,RecursionError):
                result={'isError':True,'content':[{'type':'text','text':'Invalid Atlas tool input'}]}
        else:
            return dict(response,error={'code':-32601,'message':'Method not found'})
    except ValueError:
        return dict(response,error={'code':-32602,'message':'Invalid parameters'})
    return dict(response,result=result)


def serve_stdio(source=None,target=None):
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
                response=process(strict_json(line.decode('utf-8')))
            except (UnicodeDecodeError,ValueError,RecursionError):
                response={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        if response is not None:
            target.write((json.dumps(response,ensure_ascii=False)+'\n').encode('utf-8'))
            target.flush()
