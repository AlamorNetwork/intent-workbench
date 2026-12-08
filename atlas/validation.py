"""Artifact and policy checks that never execute imported code."""
import ast
import hashlib
from configparser import ConfigParser, Error as ConfigError
import csv
import io

from .catalog import require, strict_json, strings
from .engine import evaluate_evidence, validate_engineering_contract

REPORT_TOOLS = {'ruff-json': 'Ruff', 'eslint-json': 'ESLint', 'clippy-cargo-json': 'Clippy'}


def imported_tool_report(row):
    kind, text = row['kind'], row['text']
    result = {'check': 'reported-diagnostics', 'tool': REPORT_TOOLS[kind], 'status': 'unknown',
              'provenance': 'imported', 'report_sha256': hashlib.sha256(text.encode()).hexdigest()}
    version = row.get('tool_version')
    if not isinstance(version, str) or not version.strip() or len(version) > 80:
        return {**result, 'detail': 'Declare the tool version to interpret this report'}
    result['tool_version'] = version
    try:
        document = [strict_json(line) for line in text.splitlines() if line.strip()] if kind == 'clippy-cargo-json' else strict_json(text)
        require(isinstance(document, list) and all(isinstance(item, dict) for item in document), 'Expected report records')
        if kind == 'eslint-json':
            require(all(isinstance(item.get('messages'), list) for item in document), 'Invalid ESLint record')
            messages = [message for item in document for message in item['messages']]
            require(all(isinstance(message, dict) and type(message.get('severity')) is int
                        and message['severity'] in (1, 2) for message in messages), 'Invalid ESLint message')
            errors = sum(message['severity'] == 2 for message in messages)
            warnings = len(messages) - errors
        elif kind == 'ruff-json':
            require(all(isinstance(item.get('message'), str) and isinstance(item.get('location'), dict)
                        for item in document), 'Invalid Ruff message')
            errors, warnings = len(document), 0
        else:
            messages = [item.get('message') for item in document if item.get('reason') == 'compiler-message']
            builds = [item for item in document if item.get('reason') == 'build-finished']
            require(bool(builds) and type(builds[-1].get('success')) is bool
                    and all(isinstance(message, dict) and isinstance(message.get('level'), str) for message in messages),
                    'Clippy report requires a complete build result')
            errors = sum(message['level'] == 'error' for message in messages)
            warnings = sum(message['level'] == 'warning' for message in messages)
            if not builds[-1]['success'] and not errors:
                return {**result, 'detail': 'Build failed without an error diagnostic'}
        return {**result, 'status': 'fail' if errors else 'warning' if warnings else 'pass',
                'errors': errors, 'warnings': warnings}
    except (ValueError, RecursionError):
        return {**result, 'detail': 'Malformed or incomplete tool report'}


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
        required=row.get('required_keys',[])
        require(strings(required) and len(required)<=100 and (not required or row['kind']=='json'),
                'Required keys are supported only for JSON')
        result={'name':row['name'],'requirement_ids':linked,'check':'syntax','status':'unknown'}
        try:
            if row['kind'] in REPORT_TOOLS:
                result.update(imported_tool_report(row))
            elif row['kind']=='python':
                ast.parse(row['text'],feature_version=(3,10))
                result['status']='pass'
            elif row['kind']=='json':
                document=strict_json(row['text'])
                result['status']='pass'
                if required:
                    result['check']='required-keys'
                    keys=set(document) if isinstance(document,dict) else set()
                    missing=sorted(set(required)-keys)
                    if missing:
                        result.update(status='fail',missing_keys=missing)
            elif row['kind']=='csv':
                reader=csv.reader(io.StringIO(row['text'],newline=''),strict=True)
                header=next(reader,[])
                if not strings(header) or not header or len(set(header))!=len(header):
                    raise ValueError('CSV requires distinct column names')
                if any(len(values)!=len(header) for values in reader):
                    raise ValueError('CSV rows must match header width')
                result.update(check='table-shape',status='pass')
            elif row['kind']=='ini':
                ConfigParser(interpolation=None).read_string(row['text'])
                result['status']='pass'
            else:
                result['detail']='Unsupported artifact type'
        except (SyntaxError,ValueError,RecursionError,ConfigError,csv.Error):
            result.update(status='fail',detail='Syntax or input structure could not be validated')
        if row['kind'] in {'python', 'json', 'csv', 'ini'} and result['status'] in {'pass', 'fail'}:
            result.update(verification_state='observed', artifact_sha256=hashlib.sha256(row['text'].encode()).hexdigest())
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
