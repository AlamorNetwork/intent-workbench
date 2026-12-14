"""Bundled role and skill catalog, editable documents, and validation."""

import re

from .specialist_catalog import SPECIALIST_ROLES, SPECIALIST_SKILLS

ROLE_CATALOG = [
 ('product-designer','Product Designer','ui-ux','Translate approved product goals into screen specifications'),
 ('ux-researcher','UX Researcher','ui-ux','Identify journey friction and missing user evidence'),
 ('interaction-designer','Interaction Designer','ui-ux','Specify gestures, state transitions and interaction feedback'),
 ('design-system-architect','Design System Architect','ui-ux','Maintain token/component consistency'),
 ('design-critic-reviewer','Design Critic Reviewer','ui-ux','Review fidelity with explicit visual references'),
 ('accessibility-reviewer','Accessibility Reviewer','quality','Review semantics, keyboard and adaptive behavior'),
 ('android-engineer','Android Engineer','mobile','Implement Android features with platform compatibility'),
 ('ios-engineer','iOS Engineer','mobile','Implement native Apple app features'),
 ('backend-architect','Backend Architect','backend','Design service boundaries and API contracts'),
 ('frontend-engineer','Frontend Engineer','frontend','Implement user-facing interfaces'),
 ('security-reviewer','Security Reviewer','security','Review threat model and security constraints'),
 ('qa-engineer','QA Engineer','quality','Design evidence-backed acceptance and regression tests'),
 ('performance-engineer','Performance Engineer','quality','Measure and improve performance bottlenecks'),
 ('data-engineer','Data Engineer','data','Design ingestion and data quality workflows'),
 ('technical-writer','Technical Writer','documentation','Keep project and handoff documents clear')]
DEFAULT_SKILLS = [
 {'id':'project-intent','name':'Project Intent','category':'product','description':'Read approved project intent before implementation','content':'Read PROJECT_INTENT.md, REQUIREMENTS.md, ACCEPTANCE_TESTS.md and relevant references. Report deviations with requirement IDs.'},
 {'id':'visual-fidelity','name':'Visual Fidelity Review','category':'design','description':'Compare UI against visual intent and real reference assets','content':'Inspect VISUAL_INTENT.md and reference images. Separate inspected visual results from code-only inference.'},
 {'id':'user-journey-qa','name':'User Journey QA','category':'testing','description':'Validate end-to-end user acceptance journeys','content':'Read USER_JOURNEYS.md; test actual preconditions, actions and expected outcomes. Never infer device success from compilation.'},
 {'id':'security-boundaries','name':'Security Boundaries','category':'security','description':'Check privacy and security invariants','content':'Inspect approved threat models and data boundaries. Never make irreversible decisions without approval.'},
 {'id':'documentation-maintainer','name':'Documentation Maintainer','category':'documentation','description':'Maintain documentation and honest implementation status','content':'Update documentation for verified changes. Maintain PASS/PARTIAL/FAIL/UNVERIFIED distinctly.'},
 {'id':'android-implementation','name':'Android Implementation','category':'mobile','description':'Android implementation checklist','content':'Follow approved Android API levels, Compose conventions and lifecycle constraints. Validate device-dependent behavior on a device.'},
]
EDITABLE_DOCS = {'BASE_DOCUMENTATION.md','IMPLEMENTATION_NOTES.md','DESIGN_GUIDELINES.md','SECURITY_NOTES.md','AGENT_HANDOFF.md'}
CONTRACT_REVIEW_SKILLS = [
 {'id':'context-integrity-review','name':'Context Integrity Review','category':'quality',
  'description':'Verify mandatory context retention and pinned provenance.',
  'content':'Read canonical contract and current accepted sidecar; verify dependency closure, exact critical text, budget, source hashes and manifest. Block missing mandatory information. Record actual test evidence.'},
 {'id':'offline-source-review','name':'Offline Source Review','category':'security',
  'description':'Review rights, source pins, coverage and local citations.',
  'content':'Check license permissions before acquisition; verify hashes and snapshot identity; record actual local coverage and missing sources; never invent citations or claim complete coverage.'},
]

def role_items(*, legacy=False):
    starter = [dict(id=ident, name=name, category=category, description=description,
                    source='curated-starter') for ident, name, category, description in ROLE_CATALOG]
    if legacy:
        return starter
    return starter + [
        dict(id=ident, name=name, category=category, description=description,
             source='workbench-specialist') for ident, name, category, description in SPECIALIST_ROLES
    ]


def skill_items(*, legacy=False):
    if legacy:
        return list(DEFAULT_SKILLS)
    return DEFAULT_SKILLS + CONTRACT_REVIEW_SKILLS + [
        dict(id=ident, name=name, category=category, description=description, content=content)
        for ident, name, category, description, content in SPECIALIST_SKILLS
    ]

def norm_bank_item(item,kind):
    if not isinstance(item,dict):raise ValueError('Bank entry must be object')
    item_id=str(item.get('id','')).lower().strip()
    if not re.fullmatch(r'[a-z][a-z0-9-]{1,62}',item_id):raise ValueError('Invalid bank entry id')
    out={k:str(item.get(k,''))[:limit] for k,limit in [('id',64),('name',160),('category',80),('description',1500),('source',600)]}
    if kind=='skill':out['content']=str(item.get('content',''))[:18000]
    return out

def norm_bank(p):
    bank=p.get('bank') if isinstance(p.get('bank'),dict) else {}
    skills=bank.get('skills',[]) if isinstance(bank.get('skills'),list) else []
    roles=bank.get('roles',[]) if isinstance(bank.get('roles'),list) else []
    docs=bank.get('documents',{}) if isinstance(bank.get('documents'),dict) else {}
    return {'skills':[norm_bank_item(x,'skill') for x in skills[:60]],
            'roles':[norm_bank_item(x,'role') for x in roles[:200]],
            'documents':{k:str(v)[:100000] for k,v in docs.items() if k in EDITABLE_DOCS}}

def bank_issues(p):
    bank=norm_bank(p); issues=[]
    for kind in ('skills','roles'):
        ids=[i['id'] for i in bank[kind]]
        if len(ids)!=len(set(ids)):issues.append(f'Duplicate {kind} IDs')
    return issues
