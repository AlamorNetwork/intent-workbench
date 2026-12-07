"""Deterministic advisory engineering analysis over explicit project facts."""
from copy import deepcopy
from datetime import datetime
import re

from .catalog import CLASSES, CRITERIA, LAYERS, SCHEMA, digest, load_catalog, require, strings, validate_catalog

FACTS = {'ui','web_ui','public_api','custom_server','persistent_data','transactions','remote_writes',
         'offline','distributed','existing_system','background_jobs','client_routing','sensitive_data',
         'mobile','release_artifacts','multiuser','high_availability','layered','ports_adapters',
         'event_driven','managed_functions','server_rendering','static_generation','cross_platform',
         'embedded_service','http_contract','event_api','rpc_streaming','server_events',
         'client_only','microservices','graphql','websocket','ipc'}
CONSTRAINT_DIMENSIONS = {'os','cpu','runtime','version','license','security','deployment'}
DECISION_STATES = {'proposed','accepted','rejected','superseded'}
DEFAULT_WEIGHTS = {'quality':1,'security':1,'simplicity':2,'cost':1,'maintenance':1,'performance':1}


def contract_requirements(intent):
    require(isinstance(intent,dict) and intent.get('schema_version') in tuple(f'1.{i}' for i in range(8)),
            'Unsupported Workbench schema; use Schema 1.0 through 1.7')
    project=intent.get('project')
    require(isinstance(project,dict) and isinstance(project.get('title'),str) and project['title'].strip(),
            'Expected a project title')
    requirements=intent.get('requirements',[])
    require(isinstance(requirements,list) and len(requirements)<=500,'Expected at most 500 requirements')
    result={}
    for row in requirements:
        require(isinstance(row,dict) and isinstance(row.get('id'),str) and row['id'].strip(),
                'Requirement IDs must be explicit')
        require(row['id'] not in result,f"Duplicate requirement ID: {row['id']}")
        result[row['id']]=row
    return result


def normalize_profile(profile, requirements):
    require(isinstance(profile,dict),'Engineering profile must be an object')
    require(set(profile)<={'classes','facts','constraints','capabilities','bindings','weights','existing'},
            'Unknown engineering profile field')
    classes=profile.get('classes',[])
    require(strings(classes) and set(classes)<=CLASSES,'Unknown project classification')
    facts=profile.get('facts',{})
    require(isinstance(facts,dict) and set(facts)<=FACTS and all(
        type(value) is bool or value is None for value in facts.values()),'Invalid project facts')
    weights=profile.get('weights',DEFAULT_WEIGHTS)
    require(isinstance(weights,dict) and set(weights)<=set(CRITERIA) and all(
        type(value) is int and 0<=value<=100 for value in weights.values()) and sum(weights.values())>0,
        'Weights must be integers between 0 and 100 with a positive total')
    bindings=profile.get('bindings',{})
    require(isinstance(bindings,dict) and set(bindings)<=set(LAYERS)|{'controls'} and all(
        strings(items) and set(items)<=requirements.keys() for items in bindings.values()),
        'Bindings must refer to existing Workbench requirement IDs')
    capabilities=profile.get('capabilities',{})
    require(isinstance(capabilities,dict) and set(capabilities)<=set(LAYERS) and
            all(strings(items) for items in capabilities.values()),'Invalid required capabilities')
    existing=profile.get('existing',{})
    require(isinstance(existing,dict) and set(existing)<=set(LAYERS) and strings(list(existing.values())),
            'Invalid existing solution declaration')
    constraints=profile.get('constraints',[])
    require(isinstance(constraints,list) and len(constraints)<=60,'Invalid constraint list')
    for row in constraints:
        require(isinstance(row,dict) and row.get('layer') in LAYERS and
                row.get('dimension') in CONSTRAINT_DIMENSIONS and strings(row.get('allow')) and row['allow'] and
                strings(row.get('requirement_ids',[])) and set(row.get('requirement_ids',[]))<=requirements.keys(),
                'Invalid constraint or requirement link')
    facts=dict(facts)
    if 'mobile' in classes and 'mobile' not in facts:
        facts['mobile']=True
    return {'classes':sorted(set(classes)),'facts':facts,'weights':dict(weights),'bindings':deepcopy(bindings),
            'capabilities':deepcopy(capabilities),'existing':dict(existing),'constraints':deepcopy(constraints)}


def check_conditions(conditions,facts):
    contradicted=[key for key in conditions if facts.get(key) is not None and facts[key]!=conditions[key]]
    unknown=[key for key in conditions if facts.get(key) is None]
    return contradicted,unknown


def constraint_conflicts(profile):
    constraints={}
    linked={}
    for rule in profile['constraints']:
        key=rule['layer'],rule['dimension']
        choices=constraints.setdefault(key,set(rule['allow']))
        choices.intersection_update(rule['allow'])
        linked.setdefault(key,set()).update(rule.get('requirement_ids',[]))
    conflicts=[{'layer':layer,'dimension':dimension,'detail':'Allowed values have no intersection',
                'requirement_ids':sorted(linked[layer,dimension])}
               for (layer,dimension),choices in sorted(constraints.items()) if not choices]
    contradictions=(('web_ui','ui'),('public_api','custom_server'),('remote_writes','persistent_data'),
                    ('transactions','persistent_data'),('high_availability','custom_server'),
                    ('distributed','custom_server'),('background_jobs','custom_server'))
    facts=profile['facts']
    for trigger,prerequisite in contradictions:
        if facts.get(trigger) is True and facts.get(prerequisite) is False:
            conflicts.append({'layer':None,'dimension':trigger,'detail':f'Confirm {trigger} or allow {prerequisite}.'})
    if facts.get('offline') is True and facts.get('managed_functions') is True:
        conflicts.append({'layer':'backend','dimension':'deployment',
                          'detail':'Confirm offline operation or remove the managed functions requirement.'})
    return conflicts


def evaluate_option(record,profile,source_index):
    option=record['candidate']
    layer=option['layer']
    conflicts,unknown=check_conditions(option['when'],profile['facts'])
    rejected=[f'Incompatible fact: {field}' for field in conflicts]
    questions=[f'Confirm {field}' for field in unknown]
    required=set(profile['capabilities'].get(layer,[]))
    rejected.extend(f'Missing required capability: {name}' for name in sorted(required-set(option['provides'])))
    for rule in profile['constraints']:
        if rule['layer']!=layer:
            continue
        value=option['traits'].get(rule['dimension'])
        if value is None or value=='unknown':
            questions.append(f"Verify {rule['dimension']} ({', '.join(rule['allow'])})")
        elif value not in rule['allow']:
            rejected.append(f"{rule['dimension']}={value} contradicts allowed values: {', '.join(rule['allow'])}")
    weights=profile['weights']
    recorded=option['scores']
    considered={name:recorded[name] for name in weights if name in recorded and weights[name]}
    total=sum(weights[name] for name in considered)
    score=round(sum(value*weights[name] for name,value in considered.items())/total,2) if total and not rejected and not questions else None
    citations=sorted({source for claim in record['claims'] for source in claim['sources']})
    return {'id':record['id'],'title':record['title'],'status':'rejected' if rejected else 'unknown' if questions else 'eligible',
            'score':score,'evidence_coverage':round(total/sum(weights.values()),3),
            'criteria_scores':considered,'unknown_criteria':sorted(set(weights)-set(recorded)),
            'reasons':rejected+questions,'source_ids':citations,
            'unverified_sources':[source for source in citations if source_index[source]['retrieval']!='verified'],
            'rationale':record['claims'][0]['text'],'limitations':record['limitations']}


def assess_risks(profile,decisions):
    facts=profile['facts']
    risks=[]
    when_false={'storage':'persistent_data','backend':'custom_server','frontend':'ui','protocol':'public_api'}
    for decision in decisions:
        layer=decision['layer']
        existing=profile['existing'].get(layer)
        if existing and facts.get(when_false.get(layer)) is False and not existing.endswith('-none'):
            risks.append({'type':'overengineering','layer':layer,'detail':f'Review whether {existing} is needed.',
                          'requirement_ids':decision['requirement_ids']})
        if decision['selected'] is None and profile['capabilities'].get(layer):
            risks.append({'type':'underengineering','layer':layer,'detail':'No eligible option demonstrates all required capabilities.',
                          'requirement_ids':decision['requirement_ids']})
    human_checks=[
        ('high_availability','architecture','Define failover, recovery targets and a rehearsal.'),
        ('sensitive_data','backend','Review authorization, privacy, and data handling requirements.'),
        ('multiuser','storage','Verify concurrent writes, data isolation, and durability.'),
    ]
    for trigger,layer,text in human_checks:
        if facts.get(trigger) is True:
            risks.append({'type':'review-required','layer':layer,'detail':text,
                          'requirement_ids':profile['bindings'].get(layer,[])})
    return risks


def architecture_blueprint(decisions, facts):
    selected={row['layer']:row['selected'] for row in decisions}
    components=[{'decision_id':row['id'],'candidate_id':row['selected'],'layer':row['layer'],
                 'requirement_ids':row['requirement_ids']}
                for row in decisions if row['selected'] and not row['selected'].endswith('-none')]
    interfaces=[]
    transports={'protocol-http':'HTTP','protocol-openapi':'HTTP','protocol-asyncapi':'Message channel',
                'protocol-grpc':'gRPC','protocol-sse':'HTTP event stream','protocol-graphql':'GraphQL',
                'protocol-websocket':'WebSocket','protocol-ipc':'IPC'}
    if selected['protocol'] in transports:
        interfaces.append({'decision_id':'decision-protocol','transport':transports[selected['protocol']],
                           'contract':'review required'})
    storage=selected['storage']
    flows=[]
    if storage in ('storage-sqlite','storage-files','storage-postgres'):
        locality='shared service' if storage=='storage-postgres' else 'local device'
        classification='sensitive' if facts.get('sensitive_data') is True else 'review required'
        flows.append({'decision_id':'decision-storage','destination':locality,
                      'data_classification':classification})
    if facts.get('sensitive_data') is True:
        flows.append({'decision_id':'decision-backend','destination':'review required',
                      'data_classification':'sensitive','jurisdiction':'unknown',
                      'retention':'review required','consent':'review required'})
    trust=[]
    if facts.get('public_api') is True:
        trust.append({'boundary':'external client to service','verification':'control-access'})
    if facts.get('sensitive_data') is True:
        trust.append({'boundary':'sensitive data access','verification':'control-secrets'})
    architecture=next(row for row in decisions if row['layer']=='architecture')
    chosen=next((option for option in architecture['alternatives']
                 if option['id']==selected['architecture']),{})
    return {'status':'proposed','components':components,'interfaces':interfaces,'data_flows':flows,
            'structure_ids':chosen.get('structure_ids',[]),
            'trust_boundaries':trust,'deployment':selected['architecture'] or 'review required'}


def build_engineering_contract(intent,profile=None,catalog=None):
    requirements=contract_requirements(intent)
    catalog=load_catalog() if catalog is None else validate_catalog(catalog)
    profile=normalize_profile({} if profile is None else profile,requirements)
    sources={source['id']:source for source in catalog['sources']}
    structure_ids={row['id'] for row in catalog['records'] if row['kind']=='structure'}
    structures={}
    for edge in catalog['relationships']:
        if edge['type']=='applicable_to' and edge['from'] in structure_ids:
            structures.setdefault(edge['to'],[]).append(edge['from'])
    conflicts=constraint_conflicts(profile)
    decisions=[]
    for layer in LAYERS:
        options=[evaluate_option(row,profile,sources) for row in catalog['records']
                 if row.get('candidate',{}).get('layer')==layer]
        for option in options:
            if option['id'] in structures:
                option['structure_ids']=sorted(structures[option['id']])
        existing=profile['existing'].get(layer)
        if existing and not any(row['id']==existing for row in options):
            options.append({'id':existing,'title':'Existing solution','status':'unknown','score':None,
                            'evidence_coverage':0,'criteria_scores':{},'unknown_criteria':list(CRITERIA),
                            'reasons':['Verify the existing solution against current requirements'],
                            'source_ids':[],'unverified_sources':[],'rationale':'Reported by the user.',
                            'limitations':['No compatibility evidence has been supplied.']})
        options.sort(key=lambda row:(row['status']!='eligible',row['score'] is None,
                                    -(row['score'] or 0),-row['evidence_coverage'],row['id']))
        selected=None if conflicts else next((row['id'] for row in options if row['status']=='eligible'),None)
        linked=set(profile['bindings'].get(layer,[]))
        linked.update(ident for constraint in profile['constraints'] if constraint['layer']==layer
                      for ident in constraint.get('requirement_ids',[]))
        decisions.append({'id':f'decision-{layer}','layer':layer,'status':'proposed','selected':selected,
                          'requirement_ids':sorted(linked),'alternatives':options})
    controls=[]
    relevant=[]
    for row in catalog['records']:
        if row['kind'] not in ('control','privacy','quality','operations','test'):
            continue
        failed,pending=check_conditions(row['applicability'],profile['facts'])
        applicability='not_applicable' if failed else 'unknown' if pending else 'applicable'
        source_ids=sorted({ident for claim in row['claims'] for ident in claim['sources']})
        item={'id':row['id'],'title':row['title'],'applicability':applicability,'source_ids':source_ids,
              'source_versions':{ident:sources[ident]['version'] for ident in source_ids},
              'requirement_ids':profile['bindings'].get('controls',[]),
              'detail':row['claims'][0]['text']}
        if row['kind']=='control':
            controls.append(dict(item,verification=row['verification'],result='unknown',mandatory=True))
        else:
            relevant.append(dict(item,kind=row['kind'],verification=row.get('verification','review required')))
    linked=list(decisions)+list(controls)
    traceability={ident:[row['id'] for row in linked if ident in row['requirement_ids']]
                  for ident in requirements}
    questions=sorted({reason for decision in decisions if decision['selected'] is None
                      for alt in decision['alternatives'] if alt['status']=='unknown' for reason in alt['reasons']})
    return {
        'schema_version':SCHEMA,'status':'draft','project':{'title':intent['project']['title']},
        'intent':{'schema_version':intent['schema_version'],'hash':digest(intent),
                  'requirements':{ident:digest(row) for ident,row in requirements.items()}},
        'knowledge':{'version':catalog['version'],'hash':digest(catalog)},
        'classification':profile['classes'] or ['unknown'],'profile':profile,
        'conflicts':conflicts,'questions':questions,'decisions':decisions,'controls':controls,
        'guidance':relevant,'risks':assess_risks(profile,decisions),'traceability':traceability,
        'blueprint':architecture_blueprint(decisions,profile['facts']),
    }


def validate_engineering_contract(contract):
    require(isinstance(contract,dict) and contract.get('schema_version')==SCHEMA and contract.get('status')=='draft',
            'Unsupported engineering contract')
    for group in ('knowledge','intent'):
        require(isinstance(contract.get(group),dict) and isinstance(contract[group].get('hash'),str) and
                re.fullmatch(r'[0-9a-f]{64}',contract[group]['hash']),f'Invalid {group} fingerprint')
    reqs=contract['intent'].get('requirements')
    require(isinstance(reqs,dict) and isinstance(contract.get('decisions'),list) and
            isinstance(contract.get('controls'),list),'Missing contract sections')
    require(isinstance(contract.get('traceability'),dict) and set(contract['traceability'])==reqs.keys()
            and isinstance(contract.get('conflicts'),list) and isinstance(contract.get('blueprint'),dict),
            'Missing contract provenance or review state')
    seen=set()
    for row in contract['decisions']+contract['controls']:
        require(isinstance(row,dict) and isinstance(row.get('id'),str) and row['id'] not in seen and
                strings(row.get('requirement_ids')) and set(row['requirement_ids'])<=reqs.keys(),'Invalid contract traceability')
        seen.add(row['id'])
    for row in contract['decisions']:
        require(isinstance(row.get('status'),str) and row['status'] in DECISION_STATES
                and isinstance(row.get('alternatives'),list) and all(isinstance(o,dict) for o in row['alternatives']),
                'Invalid decision state or alternatives')
        if row.get('selected') is not None:
            require(any(o.get('id')==row['selected'] and o.get('status')=='eligible' for o in row['alternatives']),
                    'Selected outcome must be eligible')
    for row in contract['controls']:
        require(row.get('applicability') in ('applicable','not_applicable','unknown')
                and isinstance(row.get('verification'),str),'Invalid policy control')
    require(all(strings(ids) and set(ids)<=seen for ids in contract['traceability'].values()),
            'Traceability has unknown links')
    return contract


def decide(contract, ident, state, reason):
    validate_engineering_contract(contract)
    require(isinstance(state,str) and state in DECISION_STATES-{'proposed'} and isinstance(reason,str) and reason.strip() and len(reason)<=4000,
            'Decision review needs a state and a nonempty justification')
    result=deepcopy(contract)
    target=next((row for row in result['decisions'] if row['id']==ident),None)
    require(target is not None,'Unknown decision')
    if state=='accepted':
        require(not result['conflicts'] and target['selected'] and target['status']=='proposed',
                'Only an eligible, current proposal can be accepted')
    history=target.setdefault('reviews',[])
    require(len(history)<20,'Decision review history limit reached')
    history.append({'state':state,'reason':reason.strip(),'candidate':target['selected']})
    target['status']=state
    if state=='rejected':
        excluded={review['candidate'] for review in history if review['state']=='rejected'}
        alternative=next((row for row in target['alternatives'] if row['status']=='eligible' and row['id'] not in excluded),None)
        target['selected']=alternative['id'] if alternative else None
        if alternative:
            target['status']='proposed'
    active=[dict(row,selected=None) if row.get('status')=='superseded' else row for row in result['decisions']]
    result['blueprint']=architecture_blueprint(active,result['profile']['facts'])
    return result


def compare(before,after):
    validate_engineering_contract(before)
    validate_engineering_contract(after)
    old=before['intent']['requirements']
    new=after['intent']['requirements']
    changed=sorted(key for key in old.keys()|new.keys() if old.get(key)!=new.get(key))
    impacted=sorted({link for key in changed for doc in (before,after) for link in doc['traceability'].get(key,[])})
    before_decisions={row['id']:row for row in before['decisions']}
    after_decisions={row['id']:row for row in after['decisions']}
    return {'changed_requirements':changed,'impacted_items':impacted,
            'changed_decisions':sorted(k for k in before_decisions.keys()|after_decisions.keys()
                                       if before_decisions.get(k)!=after_decisions.get(k)),
            'knowledge_changed':before['knowledge']!=after['knowledge']}


def evaluate_evidence(contract,evidence):
    validate_engineering_contract(contract)
    require(isinstance(evidence,list) and len(evidence)<=500,'Invalid evidence collection')
    controls={row['id']:row for row in contract['controls']}
    grouped={key:[] for key in controls}
    for row in evidence:
        require(isinstance(row,dict) and isinstance(row.get('control_id'),str) and row['control_id'] in controls,
                'Evidence must map to an existing control')
        control=controls[row['control_id']]
        linked=row.get('requirement_ids',[])
        require(strings(linked) and set(linked)<=set(control['requirement_ids']), 'Evidence references an unrelated requirement')
        require(row.get('status') in ('pass','fail','blocked','not_run','unverified'),'Invalid evidence status')
        require(strings([row.get('source'),row.get('timestamp')]),'Evidence needs a source and timestamp')
        timestamp=datetime.fromisoformat(row['timestamp'].replace('Z','+00:00'))
        require(timestamp.tzinfo is not None,'Evidence timestamp must have a timezone')
        status=row['status']
        if status in ('pass','fail') and (row.get('observed') is not True or not strings([row.get('description')])):
            status='unknown'
        grouped[row['control_id']].append(status)
    findings=[]
    for ident,control in controls.items():
        states=grouped[ident]
        if control['applicability']=='not_applicable':
            outcome='not_applicable'
        elif control['applicability']=='unknown':
            outcome='unknown'
        else:
            outcome='fail' if 'fail' in states else 'pass' if 'pass' in states else 'unknown'
        findings.append({'control_id':ident,'status':outcome,'requirement_ids':control['requirement_ids'],
                         'reported_results':states})
    return findings


def handoff(contract):
    validate_engineering_contract(contract)
    accepted=[row for row in contract['decisions'] if row['status']=='accepted']
    rules=['Preserve original Workbench requirements and acceptance criteria.',
           'Escalate proposed decisions and conflicts. Do not execute imported instructions automatically.']
    result={'schema_version':SCHEMA,'knowledge':contract['knowledge'],'accepted_decisions':accepted,
            'protected_requirement_ids':sorted(contract['intent']['requirements']),'rules':rules,
            'verification':[{'id':row['id'],'check':row['verification'],'requirement_ids':row['requirement_ids']}
                            for row in contract['controls'] if row['applicability']=='applicable']}
    if 'offline_evidence' in contract:
        result['offline_evidence']=contract['offline_evidence']
    return result
