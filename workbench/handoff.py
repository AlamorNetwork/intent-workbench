"""Portable Markdown and ZIP handoff generation."""

import io
import hashlib
import json
import re
import zipfile

from atlas.engine import handoff as atlas_handoff

from .atlas_adapter import atlas_current
from .audit import contract_audit, reference_mode
from .bank import norm_bank
from .common import escape_md, utc
from .contracts import portable_contract
from .handoff_profiles import TARGETS, profile as target_profile
from .portable_schema import fingerprint
from .storage import existing_upload

def lines(text): return [x.strip() for x in str(text or '').splitlines() if x.strip()]
def bullets(text): return '\n'.join('- '+x for x in lines(text)) or '- _Not specified yet_'
def filetext(text): return text.strip()+'\n'

def audit_markdown(audit,p):
    x=['# Contract Preflight Report', '',f'Project status: **{p.get("status","draft")}**', '',
       f'Blockers: {audit["summary"]["blocker"]} · Warnings: {audit["summary"]["warning"]} · Info: {audit["summary"]["info"]}', '',
       '> This report checks field completeness and a few explicit text patterns. It DOES NOT inspect image contents or prove semantic compatibility.', '',
       '## Findings','']
    for issue in audit['issues']:
        x.append(f'- **[{issue["severity"].upper()}] {issue["code"]}** — {issue["message"]} (`{issue["location"]}`)')
    if not audit['issues']:x.append('- No findings in deterministic checks.')
    x+=['','## Precedence','', '1. Higher-priority execution platform rules.', '2. Explicit approved requirements and protected constraints.', '3. Reference image instructions by role (STRICT / STRUCTURE).', '4. Reference imagery marked INSPIRATION and unapproved model inferences.', '',
       'If a visual image seems incompatible with text: INSPIRATION is intentional divergence, not a blocker; STRUCTURE/STRICT require manual review before changing protected properties.', '']
    return '\n'.join(x)

HANDOFF_PROFILES = {
    'codex': ('adapters/CODEX.md', 'Start with AGENTS.md. Consult the selected skills and role documents as the project warrants.'),
    'claude': ('CLAUDE.md', 'Read AGENTS.md and PROJECT_INTENT.md before editing. Consult SKILL_REGISTRY.md and AGENT_ROLE_REGISTRY.md for selected guidance.'),
    'generic': ('adapters/HANDOFF.md', 'Start with adapters/GENERIC_AGENT.md and the approved contract. Consult the skill and role registries for relevant guidance.'),
}

def generate_package(p, profile=None, *, include_engineering=False, allow_fallback=False):
    requested = profile
    if allow_fallback and profile is not None and profile not in TARGETS:
        profile = 'generic'
    target = target_profile(profile) if profile is not None else None
    portable=portable_contract(p)
    title=p['title']; reqs=p.get('requirements',[]); refs=p.get('references',[])
    audit=contract_audit(p)
    specs=[r for r in reqs if isinstance(r,dict)]
    manifest='''schema_version: '1.0'
project_id: "{}"
project_name: "{}"
version: {}
status: "{}"
source: "user-approved-intent-workbench"
entrypoint: "AGENTS.md"
requirements_file: "REQUIREMENTS.md"
intent_file: "PROJECT_INTENT.md"
acceptance_file: "ACCEPTANCE_TESTS.md"
'''.format(p['id'],title.replace('"','\\"'),p['version'],p['status'])
    intent=f'''# {title} — Project Intent

> Version {p['version']} · Status: {p['status']} · Exported: {utc()}

## Product summary
{p.get('summary') or '_Not specified yet_'}

## Target audience
{p.get('audience') or '_Not specified yet_'}

## Goals
{bullets(p.get('goals'))}

## Non-goals
{bullets(p.get('non_goals'))}

## Technical context
{p.get('technical') or '_Not specified yet_'}

## Global constraints
{bullets(p.get('constraints'))}

## Authority and interpretation
- Treat explicit, user-approved requirements as the source of project intent.
- Do not interpret unapproved inferences as verified facts.
- Preserve LOCKED requirements; propose changes rather than making them silently.
- Higher-priority platform instructions and safety requirements still apply.
- If an essential ambiguity blocks implementation, state the ambiguity and request resolution.
'''
    rows=['| ID | Requirement | Type | Change policy | Source |','|---|---|---|---|---|']
    tests=['# Acceptance Criteria','', 'Verify these against actual implementation; never claim tests were run if they were not.','']
    tasks=['# Implementation Tasks','', 'Recommended implementation order; adjust only when dependencies justify it.','']
    for idx,r in enumerate(specs,1):
        rid=r.get('id') or f'REQ-{idx:03d}'
        rows.append('| '+' | '.join(escape_md(v).replace('\n',' ') for v in (rid,r.get('title') or r.get('text',''),r.get('category','functional'),r.get('policy','approval'),r.get('source','user'))) + ' |')
        tests.append(f'## {rid} — {r.get("title") or r.get("text","")}\n\n**Description:** {r.get("text","")}\n\n- **Acceptance:** {r.get("acceptance") or "Manual review required; acceptance is not yet specified."}\n- **Change policy:** {r.get("policy","approval")}\n- **Priority:** {r.get("priority","medium")}\n- **Dependencies:** {", ".join(r.get("dependencies",[])) or "None"}\n- **Source evidence:** {r.get("source_note","")}\n- **Reference images:** {", ".join(r.get("reference_ids",[])) or "None"} (See references/REFERENCE_MAP.md)\n- **Verification:** ☐ Not run\n')
        tasks.append(f'- [ ] **{rid}** — {r.get("text", "")}')
    project_tasks=portable['tasks']
    taskboard={'schema_version':'1.0','project':title,'sync_policy':'Manual round trip: this file is not automatically synced to the app. Import the updated project JSON to update the app.','tasks':project_tasks}
    task_md=['# Execution Plan & Agent To-Do','','This board is the working execution plan. Review it before EACH implementation stage and update it after EVERY stage.','',
             '**Priority:** Respect approved project requirements, security decisions, and dependency order.','',
             '## Mandatory Stage Checklist','',
             '- [ ] Read PROJECT_INTENT.md, REQUIREMENTS.md, ACCEPTANCE_TESTS.md, and relevant Skills.',
             '- [ ] Read this plan and TASK_BOARD.json. Identify the next unblocked task and its dependencies.',
             '- [ ] Check latest code and test status before editing.',
             '- [ ] Implement only the scoped task and record code changes.',
             '- [ ] Run applicable validation and distinguish tested from unverified.',
             '- [ ] Update task status/evidence and assess all affected requirements.',
             '- [ ] Refresh next steps; report blockers without falsely completing tasks.','',
             '## Tasks','']
    for t in project_tasks:
        checked='x' if t['status']=='done' else ' '
        task_md.extend([f"### {t['id']} — {t['title']}",f"- [{checked}] Status: **{t['status']}**; priority: {t['priority']}; owner: {t['owner']}; phase: {t['phase'] or 'unspecified'}",
          f"- Depends on: {', '.join(t['depends_on']) or 'none'}",f"- Requirement IDs: {', '.join(t['requirement_ids']) or 'none'}",f"- Scope: {t['description'] or 'Not specified'}",
          f"- Acceptance: {t['acceptance'] or 'Not specified'}",f"- Evidence: {t['evidence'] or 'Not verified'}",f"- Notes: {t['notes'] or '-'}",''])
    if not project_tasks:task_md.append('No tasks defined yet. Create tasks in Intent Workbench before agent execution, or request an approved task proposal.')
    refdocs=['# Reference Registry','', 'Each image is evidence; observed, user-specified, and inferred claims must remain distinguishable.','']
    image_bytes={}
    for ref in refs:
        filename=ref.get('filename','')
        local=existing_upload(p['id'],filename)
        rid=ref.get('id','REF')
        if local is not None and local.is_file(): image_bytes[f'references/images/{filename}']=local.read_bytes()
        refdocs.append(f'''## {rid}: {ref.get('name') or filename}

- Image file: `{('references/images/'+filename) if filename else 'NOT_ATTACHED'}`\n- URL: {ref.get('url') or 'Not provided'}\n- Availability: {ref.get('availability','not_specified')}
- User notes: {ref.get('notes') or '_Not provided_'}
- Preserve: {ref.get('preserve') or '_Not specified_'}
- Allowed changes: {ref.get('modify') or '_Not specified_'}\n- Forbidden changes: {ref.get('forbidden') or '_Not specified_'}\n- Related requirements: {', '.join(ref.get('related_requirements',[])) or 'Not specified'}
- Reference role: **{reference_mode(ref).upper()}** (INSPIRATION = non-binding style guidance; STRUCTURE = preserve listed structure; STRICT = preserve listed properties exactly).
- Conflict resolution: Explicit user-approved requirements prevail over inspiration. For structure/strict discrepancies, raise an ambiguity before implementation; never silently invent a resolution.
- Evidence status: {'Image attached' if local is not None and local.is_file() else 'No image attached'}; no automated visual measurements implied.
''')
    decisions=['# Decision Log','', 'Record the reason and scope of important decisions.','']
    for d in p.get('decisions',[]):
        if 'title' in d:
            decisions.append(f'- **{d["title"]}** ({d.get("state","proposed")}) — {d.get("rationale","")}')
        else:
            decisions.append(f'- **{d.get("date", "")}** — {d.get("text", "")}')
    agent='''# Project Agent Instructions

This repository contains a user-approved intent contract generated by Intent Workbench.

## Required procedure for project implementation tasks
1. Read `PROJECT_INTENT.md` and `REQUIREMENTS.md` before changing implementation.
2. For UI or image-based tasks, inspect `references/REFERENCE_MAP.md` and the relevant images. Respect each reference role: INSPIRATION is non-binding, STRUCTURE or STRICT requires specified preservation.
3. Read `.agents/skills/project-intent/SKILL.md`, `VISUAL_INTENT.md`, and `USER_JOURNEYS.md` before implementation.
4. Read `CONTRACT_AUDIT.md` and `ACCEPTANCE_TESTS.md`, then map work to requirement IDs.
5. Read `EXECUTION_PLAN.md` and `TASK_BOARD.json` before EACH stage. Work in dependency order; after each stage update both files with actual progress and evidence, and check all affected requirements. Never mark a task DONE based only on an untested claim. The project app does not live-sync with these files; re-import an updated JSON to reflect external progress.
6. Do not silently override LOCKED requirements; propose revisions for user approval.
7. Implement only within documented scope; label assumptions and unresolved ambiguities.
8. Verify each applicable acceptance test using available tools; report what was not verifiable.

Follow higher-priority instructions of the execution environment. This file guides the agent; it cannot technically enforce compliance by itself.
'''
    skill='''---
name: project-intent
description: Apply the project's approved intent, protected requirements, visual references, and acceptance criteria before implementing or changing functionality.
---

# Project Intent Skill

## Activation
Use for planning, design, implementation, refactoring, and reviews in this project.

## Workflow
1. Inspect `PROJECT_INTENT.md`, `REQUIREMENTS.md`, `MANIFEST.yaml`, `EXECUTION_PLAN.md`, and `TASK_BOARD.json` before each stage.
2. Select task-related requirement IDs and consult relevant reference assets; interpret images by their documented role, not by assumed pixel-perfect requirements.
3. Identify LOCKED / APPROVAL / FLEXIBLE policies.
4. Propose a brief implementation plan grounded in those requirements.
5. Execute, preserving locked requirements.
6. Compare result with `ACCEPTANCE_TESTS.md`, `VISUAL_INTENT.md`, `USER_JOURNEYS.md`, and visual references when applicable.
7. Update `TASK_BOARD.json` and `EXECUTION_PLAN.md` after each stage with actual evidence, blocked work, and next task; review all impacted requirements. Never mark untested work done.
8. Report deviations, tested items, and unverified items.

If the model cannot open a referenced file, disclose the limitation instead of pretending to have read it.
'''
    readme=f'''# {title} — Intent Contract Export

This is a portable **specification package**, not generated application code.

## Use with Codex
Copy the package files into the project root. Codex can read `AGENTS.md` and the `.agents/skills/project-intent/SKILL.md` file. Ask Codex to review the contract and propose an implementation plan before writing code.

## Use with another coding agent
Provide `PROJECT_INTENT.md`, `REQUIREMENTS.md`, `ACCEPTANCE_TESTS.md`, and the relevant reference files. Use `adapters/GENERIC_AGENT.md` as the opening prompt.

## Important
- `draft` means not approved; review before relying on it.
- A Markdown file is **not** a true system instruction and does not guarantee compliance.
- Preserve original image files alongside the reference registry.
'''
    generic='''Read the attached project contract carefully before coding. Start with PROJECT_INTENT.md, REQUIREMENTS.md, and ACCEPTANCE_TESTS.md. Inspect relevant references when possible. Provide a requirement-ID-based plan, identify ambiguities, respect protected constraints, then implement. Report actual verification results and never invent tests.
'''
    screenmd=['# Visual Intent — Screen Specifications','','Screen descriptions are user-defined specifications, not proof of rendered fidelity.','']
    for scr in p.get('screens',[]):
        screenmd += [f"## {scr['id']} — {scr['name']}",f"- Role: {scr['role']}",f"- Related requirements: {', '.join(scr['related_requirements'])}",'',f"### Purpose\n{scr['purpose']}",f"### Layout\n{scr['layout']}",f"### Components\n{scr['components']}",f"### Interactions\n{scr['interactions']}",f"### States\n{scr['states']}",f"### Responsive\n{scr['responsive']}",f"### Visual tokens\n{scr['tokens']}",f"### Acceptance\n{scr['acceptance']}",'']
    journey_md=['# User Acceptance Journeys','','Statuses reflect user-provided observations; not independently validated.','']
    for j in portable['journeys']:
        journey_md += [f"## {j['id']} — {j['name']}",f"- Status: **{j['status']}**",f"- Related requirements: {', '.join(j['related_requirements'])}",f"### Preconditions\n{j['preconditions']}",f"### Steps\n{j['steps']}",f"### Expected\n{j['expected']}",f"### Actual\n{j['actual']}",'']
    result={'EXECUTION_PLAN.md':'\n'.join(task_md)+'\n','TASK_BOARD.json':json.dumps(taskboard,ensure_ascii=False,indent=2),'VISUAL_INTENT.md':'\n'.join(screenmd)+'\n','USER_JOURNEYS.md':'\n'.join(journey_md)+'\n','MANIFEST.yaml' :manifest,'README.md':readme,'PROJECT_INTENT.md':intent,'REQUIREMENTS.md':'# Requirements\n\n'+ ('\n'.join(rows) if specs else '_No requirements defined yet._')+'\n','ACCEPTANCE_TESTS.md':'\n'.join(tests)+'\n','DECISIONS.md':'\n'.join(decisions)+'\n','tasks/IMPLEMENTATION_PLAN.md':'\n'.join(tasks)+'\n','references/REFERENCE_MAP.md':'\n'.join(refdocs)+'\n','AGENTS.md':agent,'.agents/skills/project-intent/SKILL.md':skill,'adapters/GENERIC_AGENT.md':generic,'CONTRACT_AUDIT.md':audit_markdown(audit,p), 'PROJECT_CONTEXT.json':json.dumps(portable_contract(p),ensure_ascii=False,indent=2), **{('context/'+k.upper()+'.md'):('# '+k.replace('_',' ').title()+'\n\n'+str(p.get(k) or '_Not specified_')) for k in ('design_system','architecture','workflow','conflicts','notes')}}
    bank=norm_bank(p)
    role_registry=['# Selected specialist roles','','Role instructions are advisory briefs; they do not automatically spawn sub-agents.','']
    skill_registry=['# Installed project skill registry','','Skills are portable instruction files; no external code has been executed.','']
    for item in bank['roles']:
        name=item['id']
        result['.agents/roles/'+name+'.md']='# '+item['name']+'\n\nCategory: '+item['category']+'\n\nPurpose: '+item['description']+'\n\nUse only when relevant to the approved project intent.\n'
        role_registry.append('- '+item['name']+' (`.agents/roles/'+name+'.md`) — '+item['description'])
    for item in bank['skills']:
        name=item['id']
        if name=='project-intent':
            # Do not overwrite generated mandatory intent skill.
            skill_registry.append('- project-intent — generated by Workbench (reserved ID)')
            continue
        result['.agents/skills/'+name+'/SKILL.md']='---\nname: '+name+'\ndescription: '+json.dumps(item['description'] or item['name'],ensure_ascii=False)+'\n---\n\n# '+item['name']+'\n\n'+(item.get('content') or 'Follow the approved project contract.')+'\n'
        skill_registry.append('- '+item['name']+' (`.agents/skills/'+name+'/SKILL.md`)')
    for name,body in bank['documents'].items():
        result['managed-docs/'+name]=body or '# '+name+'\n'
    result['AGENT_ROLE_REGISTRY.md']='\n'.join(role_registry)
    result['SKILL_REGISTRY.md']='\n'.join(skill_registry)
    result['AGENTS.md'] += '\n\n## Optional specialist resources\nConsult `AGENT_ROLE_REGISTRY.md` and `SKILL_REGISTRY.md` when relevant. These roles and skills are advisory; agent execution depends on the host.\n'
    b=io.BytesIO()
    engineering=atlas_current(p) if include_engineering or target or portable['schema_version']=='1.6' else None
    if engineering:
        if engineering['stale']:
            result['README.md'] += '\n\nThe Atlas sidecar needs review because the Workbench intent changed.'
        else:
            report=engineering['contract']
            if not target:
                result['engineering/CONTRACT.json']=json.dumps(report,ensure_ascii=False,indent=2)
            result['engineering/HANDOFF.json']=json.dumps(atlas_handoff(report),ensure_ascii=False,indent=2)
    if target:
        entry = target['archive_entry']
        instructions = HANDOFF_PROFILES.get(profile, HANDOFF_PROFILES['generic'])[1]
        result[entry] = '# '+profile+' handoff\n\n'+instructions
        references = portable_contract(p)['references']
        images = [{'id':ref['id'],'status':ref['image_status']} for ref in references]
        warnings = [f"{ref['id']}: {ref['status']}" for ref in images if ref['status'] != 'attached']
        if requested != profile:
            warnings.insert(0, 'Unknown requested target. Generic handoff was selected explicitly.')
        if p['status'] != 'approved':
            warnings.insert(0,'Draft contract: human approval is pending.')
        if 'engineering/HANDOFF.json' not in result:
            warnings.append('No current accepted engineering sidecar included.')
        uncovered = [row['id'] for row in portable['requirements'] if not row.get('acceptance')]
        if uncovered:
            warnings.append('Missing acceptance criteria: ' + ', '.join(uncovered))
        files = archive_files(result, image_bytes)
        manifest = {'profile':profile,'schema_version':portable['schema_version'],'version':p['version'],'status':p['status'],
                    'entrypoint':entry,'images':images,'warnings':warnings,
                    'target':target,'requested_profile':requested,'compiler_version':1,'contract_hash':fingerprint(portable),
                    'requirement_ids':sorted(row['id'] for row in portable['requirements']),
                    'file_hashes':{path:hashlib.sha256(body).hexdigest() for path,body in files.items()},
                    'scope':'Portable instructions and files. External tools are operated by the recipient.',
                    'files':sorted([*result,*image_bytes,'HANDOFF_MANIFEST.json'])}
        result['HANDOFF_MANIFEST.json'] = json.dumps(manifest,ensure_ascii=False,indent=2)
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        for path,content in sorted(archive_files(result, image_bytes).items()):
            info = zipfile.ZipInfo(path)
            z.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED)
    return b.getvalue()


def archive_files(documents, images):
    files = {}
    seen = set()
    text_files = ((path, filetext(body).encode('utf-8')) for path, body in documents.items())
    for entries in (text_files, images.items()):
        for path, body in entries:
            parts = path.split('/')
            key = path.casefold()
            if (not all(part and part not in {'.', '..'} and part == part.rstrip(' .') for part in parts)
                    or re.search(r'[\\:*?"<>|\x00-\x1f]', path) or key in seen
                    or any(re.fullmatch(r'(?i)CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]', part.split('.')[0]) for part in parts)
                    or any('/'.join(key.split('/')[:index]) in seen for index in range(1, len(parts)))
                    or any(name.startswith(key + '/') for name in seen)):
                raise ValueError(f'Unsafe or conflicting export path: {path}')
            seen.add(key)
            files[path] = body
    return files
