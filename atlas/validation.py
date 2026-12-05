"""Artifact and policy checks that never execute imported code."""
import ast

from .catalog import require, strict_json, strings
from .engine import evaluate_evidence, validate_engineering_contract


def validate_artifacts(contract,artifacts):
    contract=validate_engineering_contract(contract)
    require(isinstance(artifacts,list) and len(artifacts)<=100,'Invalid artifact collection')
    requirements=contract['intent']['requirements']
    results=[]
    for row in artifacts:
        require(isinstance(row,dict) and strings([row.get('name'),row.get('kind')]) and
                isinstance(row.get('text'),str) and len(row['text'])<=250000,'Invalid artifact descriptor')
        linked=row.get('requirement_ids',[])
        require(strings(linked) and set(linked)<=requirements.keys(),'Unknown artifact requirement ID')
        result={'name':row['name'],'requirement_ids':linked,'check':'syntax','status':'unknown'}
        try:
            if row['kind']=='python':
                ast.parse(row['text'],feature_version=(3,10))
                result['status']='pass'
            elif row['kind']=='json':
                strict_json(row['text'])
                result['status']='pass'
            else:
                result['detail']='Unsupported artifact type'
        except (SyntaxError,ValueError,RecursionError):
            result.update(status='fail',detail='Syntax or input structure could not be validated')
        results.append(result)
    return results


def evaluate_policies(contract,evidence,exceptions=None):
    findings=evaluate_evidence(contract,evidence)
    controls={row['id']:row for row in contract['controls']}
    exceptions=[] if exceptions is None else exceptions
    require(isinstance(exceptions,list) and len(exceptions)<=100,'Invalid policy exceptions')
    index={}
    for item in exceptions:
        require(isinstance(item,dict) and isinstance(item.get('control_id'),str) and
                item['control_id'] in controls and strings([item.get('reason'),item.get('approved_by')]),
                'Exceptions require a recognized control, reason and approver')
        ident=item['control_id']
        require(ident not in index,'Duplicate policy exception')
        require(not controls[ident].get('mandatory'),'A mandatory control cannot be waived')
        index[ident]=item
    for finding in findings:
        control=controls[finding['control_id']]
        finding['severity']='mandatory' if control.get('mandatory') else 'advisory'
        finding['source_ids']=control.get('source_ids',[])
        finding['exception']=index.get(finding['control_id'])
    return {'findings':findings,'ready':all(row['status'] in ('pass','not_applicable')
                                           for row in findings if row['severity']=='mandatory')}
