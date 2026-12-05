"""Project defaults and normalization of contract records."""

import uuid

from .common import utc

REFERENCE_MODES = {'inspiration', 'structure', 'strict'}
CATEGORIES = ['functional','ui','ux','technical','architecture','security','privacy','accessibility','performance','data','integration','testing','deployment','localization','media','storage','cryptography','authentication','compatibility','reliability','compliance','documentation','maintenance','other']
POLICIES = {'locked','approval','flexible'}
SOURCES = {'user','approved','document','image','inferred','unspecified'}
PRIORITIES = {'critical','high','medium','low'}

def norm_requirement(r,i):
    if not isinstance(r,dict): raise ValueError('Invalid requirement item')
    category=str(r.get('category','functional')).lower().strip()
    if category not in CATEGORIES: category='other'
    policy=str(r.get('policy','approval')).lower().strip()
    if policy not in POLICIES: policy='approval'
    source=str(r.get('source','user')).lower().strip()
    if source not in SOURCES: source='unspecified'
    priority=str(r.get('priority','medium')).lower().strip()
    if priority not in PRIORITIES: priority='medium'
    return {'id':str(r.get('id') or f'REQ-{i+1:03d}')[:30],
            'title':str(r.get('title',''))[:300], 'text':str(r.get('text') or r.get('description') or '')[:5000],
            'category':category, 'policy':policy, 'source':source,
            'source_note':str(r.get('source_note',''))[:800],
            'acceptance':str(r.get('acceptance') or '')[:5000],
            'priority':priority,'dependencies':[str(x)[:30] for x in (r.get('dependencies') or [])[:30]] if isinstance(r.get('dependencies'),list) else [],
            'phase':str(r.get('phase',''))[:100],
            'reference_ids':[str(x)[:30] for x in (r.get('reference_ids') or [])[:50]] if isinstance(r.get('reference_ids'),list) else []}

def norm_reference(r,i):
    if not isinstance(r,dict):raise ValueError('Invalid reference item')
    mode=str(r.get('mode','inspiration')).lower()
    if mode not in REFERENCE_MODES:mode='inspiration'
    return {'id':str(r.get('id') or f'REF-{i+1:03d}')[:30], 'name':str(r.get('name') or '')[:250],
            'filename':'', 'url':str(r.get('url') or '')[:1500], 'availability':str(r.get('availability') or 'mentioned_only')[:40],
            'notes':str(r.get('notes') or '')[:5000], 'preserve':str(r.get('preserve') or '')[:5000],
            'modify':str(r.get('modify') or '')[:5000], 'forbidden':str(r.get('forbidden') or '')[:5000],
            'related_requirements':[str(x)[:30] for x in (r.get('related_requirements') or [])[:80]] if isinstance(r.get('related_requirements'),list) else [],
            'mode':mode}


VISUAL_ROLES={'required','inspiration','unspecified'}
JOURNEY_STATUSES={'not_run','pass','fail','blocked','unverified'}
def norm_screen(x,i):
    if not isinstance(x,dict):raise ValueError('Invalid screen item')
    return {'id':str(x.get('id') or f'UI-{i+1:03d}')[:35], 'name':str(x.get('name') or '')[:200],
      'purpose':str(x.get('purpose') or '')[:3000], 'layout':str(x.get('layout') or '')[:5000],
      'components':str(x.get('components') or '')[:5000], 'interactions':str(x.get('interactions') or '')[:5000],
      'states':str(x.get('states') or '')[:3000], 'responsive':str(x.get('responsive') or '')[:3000],
      'tokens':str(x.get('tokens') or '')[:3000], 'acceptance':str(x.get('acceptance') or '')[:5000],
      'role':x.get('role') if x.get('role') in VISUAL_ROLES else 'unspecified',
      'related_requirements':[str(y)[:35] for y in (x.get('related_requirements') or [])[:60]] if isinstance(x.get('related_requirements'),list) else []}
def norm_journey(x,i):
    if not isinstance(x,dict):raise ValueError('Invalid journey item')
    return {'id':str(x.get('id') or f'UAT-{i+1:03d}')[:35], 'name':str(x.get('name') or '')[:200],
      'preconditions':str(x.get('preconditions') or '')[:4000], 'steps':str(x.get('steps') or '')[:6000],
      'expected':str(x.get('expected') or '')[:5000], 'actual':str(x.get('actual') or '')[:5000],
      'status':x.get('status') if x.get('status') in JOURNEY_STATUSES else 'not_run',
      'related_requirements':[str(y)[:35] for y in (x.get('related_requirements') or [])[:60]] if isinstance(x.get('related_requirements'),list) else []}

# v0.7: portable, editable execution task board.
TASK_STATUSES={'todo','in_progress','blocked','done'}
TASK_OWNERS={'agent','user','reviewer','unassigned'}
def norm_task(t,i):
    if not isinstance(t,dict):raise ValueError('Invalid task item')
    status=str(t.get('status','todo')).lower()
    if status not in TASK_STATUSES:status='todo'
    priority=str(t.get('priority','medium')).lower()
    if priority not in PRIORITIES:priority='medium'
    owner=str(t.get('owner','agent')).lower()
    if owner not in TASK_OWNERS:owner='agent'
    r={
      'id':str(t.get('id') or f'TASK-{i+1:03d}')[:36],
      'title':str(t.get('title') or '')[:250],
      'description':str(t.get('description') or '')[:5000],
      'phase':str(t.get('phase') or '')[:100],
      'status':status,'priority':priority,'owner':owner,
      'depends_on':[str(v)[:36] for v in (t.get('depends_on') or [])[:100]] if isinstance(t.get('depends_on'),list) else [],
      'requirement_ids':[str(v)[:36] for v in (t.get('requirement_ids') or [])[:100]] if isinstance(t.get('requirement_ids'),list) else [],
      'acceptance':str(t.get('acceptance') or '')[:6000],
      'evidence':str(t.get('evidence') or '')[:6000],
      'notes':str(t.get('notes') or '')[:6000],
    }
    if status=='done' and not r['evidence'].strip():
        raise ValueError(f"{r['id']}: completed tasks require verification evidence")
    return r

def task_issues(tasks,requirements):
    out=[];ids={t['id'] for t in tasks}; req_ids={r['id'] for r in requirements}
    for t in tasks:
        if not t['title'].strip():out.append(f"{t['id']}: missing title")
        if t['id'] in t['depends_on']:out.append(f"{t['id']}: self-dependency")
        for dep in t['depends_on']:
            if dep not in ids:out.append(f"{t['id']}: unknown dependency {dep}")
        for rid in t['requirement_ids']:
            if rid not in req_ids:out.append(f"{t['id']}: unknown requirement {rid}")
    if len(ids)!=len(tasks):out.append('Duplicate task IDs')
    graph={t['id']:t['depends_on'] for t in tasks};visiting=set();visited=set()
    def check(n):
        if n in visiting:return True
        if n in visited:return False
        visiting.add(n)
        for d in graph.get(n,[]):
            if d in graph and check(d):return True
        visiting.remove(n);visited.add(n);return False
    if any(check(k) for k in graph if k not in visited):out.append('Circular task dependency')
    return out

# v0.5 bank: catalog entries are advisory metadata, never executable code.

# Reference relationships may originate from either side of the JSON contract.
def reconcile_reference_links(p):
    reqs=p.get('requirements',[]); refs=p.get('references',[])
    by_req={r.get('id'):r for r in reqs}
    by_ref={r.get('id'):r for r in refs}
    for req in reqs:
        for refid in req.get('reference_ids',[]):
            ref=by_ref.get(refid)
            if ref is not None and req['id'] not in ref.get('related_requirements',[]):
                ref.setdefault('related_requirements',[]).append(req['id'])
    for ref in refs:
        for reqid in ref.get('related_requirements',[]):
            req=by_req.get(reqid)
            if req is not None and ref['id'] not in req.get('reference_ids',[]):
                req.setdefault('reference_ids',[]).append(ref['id'])
    return p

def default_project(title):
    return dict(id=uuid.uuid4().hex,title=title,summary='',audience='',goals='',non_goals='',technical='',constraints='',requirements=[],references=[],screens=[],journeys=[],tasks=[],bank={'skills':[],'roles':[],'documents':{}},decisions=[],design_system='',architecture='',workflow='',conflicts='',notes='',status='draft',version=1,created_at=utc(),updated_at=utc())
