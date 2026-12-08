"""Advisory classification, impact and invariant checks for contract revisions."""

import re
from graphlib import CycleError, TopologicalSorter

from .portable_schema import fingerprint


WORDS = re.compile(r'\w+', re.UNICODE)
NUMBERS = re.compile(r'\d+(?:[.,]\d+)?')
NEGATION = {'not', 'never', 'without', 'prohibit', 'forbid', 'نمی', 'نباید', 'بدون'}
SECURITY = {'auth', 'authentication', 'authorization', 'encryption', 'password', 'secret', 'token', 'permission'}


def segments(path):
    return [part.replace('~1', '/').replace('~0', '~') for part in path.split('/')[1:]]


def advisory_changes(changes):
    result = []
    for change in changes:
        parts = segments(change['path'])
        field = parts[-1] if parts else ''
        before, after = change.get('before'), change.get('after')
        tags = []
        if field in ('acceptance', 'expected'):
            tags.append('acceptance')
        if field in ('policy', 'constraints'):
            tags.append('scope')
        if field == 'priority':
            tags.append('priority')
        if any(isinstance(value, dict) and value.get('category') == 'security' for value in (before, after)):
            tags.append('security')
        if isinstance(before, str) and isinstance(after, str):
            left, right = (WORDS.findall(text.casefold()) for text in (before, after))
            if (set(left) | set(right)) & SECURITY:
                tags.append('security')
            if (set(left) & NEGATION) != (set(right) & NEGATION) or NUMBERS.findall(before) != NUMBERS.findall(after):
                tags.append('behavior')
            if not tags and left == right and before.split() == after.split():
                tags.append('wording')
        if not tags and len(parts) == 2 and parts[0] == 'requirements' and change['type'] != 'modified':
            tags.append('scope')
        result.append({**change, 'classifications': sorted(set(tags)) or ['unknown'],
                       'confidence': 'pattern_match' if tags else 'unknown', 'advisory': True})
    return result


def impact_report(contract, requirement_ids):
    reverse = {}
    fields = {'requirements': ('dependencies',), 'tasks': ('depends_on', 'requirement_ids'),
              'journeys': ('related_requirements',), 'screens': ('related_requirements',),
              'references': ('related_requirements',), 'decisions': ('requirement_ids',)}
    for collection, keys in fields.items():
        for item in contract.get(collection, []):
            for key in keys:
                for upstream in item.get(key, []):
                    reverse.setdefault(upstream, set()).add((item['id'], f'{collection}.{key}'))
    for link in contract.get('trace_links', []):
        reverse.setdefault(link['to_id'], set()).add((link['from_id'], link['relation']))
    origin = set(requirement_ids)
    visited = set(origin)
    queue = [(ident, 0) for ident in sorted(origin)]
    impacts = []
    for ident, distance in queue:
        for dependent, edge in sorted(reverse.get(ident, ())):
            if dependent not in visited:
                visited.add(dependent)
                queue.append((dependent, distance + 1))
                impacts.append({'id': dependent, 'via': ident, 'reason': edge, 'distance': distance + 1})
    return {'requirements': sorted(origin), 'affected': impacts}


def regression_report(before, after, changes, approvals=(), *, evidence=()):
    protected = {row['id'] for row in before.get('requirements', [])
                 if row.get('policy') == 'locked' or row.get('category') == 'security'}
    approved_decisions = {row['id'] for row in before.get('decisions', []) if row.get('state') == 'accepted'}
    allowed = {item['change_hash'] for item in approvals
               if item.get('reason') and item.get('approval_evidence')}
    findings = []
    for change in changes:
        parts = segments(change['path'])
        protected_requirement = len(parts) >= 2 and parts[0] == 'requirements' and parts[1] in protected
        approved_decision = len(parts) >= 2 and parts[0] == 'decisions' and parts[1] in approved_decisions
        acceptance_regression = len(parts) >= 3 and parts[0] == 'requirements' and parts[-1] == 'acceptance' and (
            bool(change.get('before')) and not change.get('after'))
        if protected_requirement or approved_decision or acceptance_regression or parts in (['constraints'], ['project', 'constraints']):
            digest = fingerprint(change)
            findings.append({'path': change['path'], 'change_hash': digest,
                             'state': 'approved_exception' if digest in allowed else 'unapproved_change'})
    known = {row['id'] for row in after.get('requirements', [])}
    for row in after.get('requirements', []):
        missing = sorted(set(row.get('dependencies', [])) - known)
        if missing:
            findings.append({'id': row['id'], 'missing_ids': missing, 'state': 'missing_dependency'})
    known_tasks = {row['id'] for row in after.get('tasks', [])}
    for row in after.get('tasks', []):
        missing = sorted((set(row.get('depends_on', [])) - known_tasks) | (set(row.get('requirement_ids', [])) - known))
        if missing:
            findings.append({'id': row['id'], 'missing_ids': missing, 'state': 'missing_dependency'})
    for collection, dependency in (('requirements', 'dependencies'), ('tasks', 'depends_on')):
        edges = {row['id']: sorted(row.get(dependency, []))
                 for row in sorted(after.get(collection, []), key=lambda row: row['id'])}
        try:
            TopologicalSorter(edges).prepare()
        except CycleError as error:
            findings.append({'collection': collection, 'path_ids': error.args[1], 'state': 'dependency_cycle'})
    for row in evidence:
        affected = sorted(known.intersection(row.get('requirement_ids', [])))
        if row.get('verification_state') == 'stale' and affected:
            findings.append({'reason': 'evidence targets another revision', 'requirement_ids': affected,
                             'state': 'stale_evidence'})
    return {'before_hash': fingerprint(before), 'after_hash': fingerprint(after), 'findings': findings,
            'passed': all(row['state'] == 'approved_exception' for row in findings)}


def completeness_review(contract):
    engineering = contract.get('engineering_profile', {})
    classes = set(engineering.get('classes', []))
    facts = engineering.get('facts', {})
    results = [{'criterion': 'project_class', 'state': 'satisfied' if classes else 'unknown',
                'question': 'Which project classes apply?', 'severity': 'info' if classes else 'blocker'}]
    security_requirements = [row for row in contract.get('requirements', [])
                             if row.get('category') == 'security' and row.get('acceptance')]
    for field, keywords in {'authorization': {'authorize', 'authorization', 'access'},
                            'data_classification': {'classification', 'retention', 'sensitive'}}.items():
        applies = facts.get('sensitive_data') is True or facts.get('multiuser') is True
        evidence = [row['id'] for row in security_requirements if keywords.intersection(
            WORDS.findall((row.get('title', '') + ' ' + row.get('text', '')).casefold()))]
        state = 'satisfied' if applies and evidence else 'missing' if applies else 'unknown'
        if not applies and (facts.get('client_only') is True and facts.get('persistent_data') is False
                            or facts.get('sensitive_data') is False and facts.get('multiuser') is False):
            state = 'not_applicable'
        results.append({'criterion': field, 'state': state, 'severity': 'blocker' if state == 'missing' else 'info',
                        'evidence_ids': evidence, 'question': f'What policy applies to {field.replace("_", " ")}?'})
    return {'criteria': results, 'ready': not any(row['severity'] == 'blocker' for row in results)}


def drift_review(contract, changed_ids, evidence, *, baseline=None, regression=None):
    observed = {}
    provenance = {}
    approved_baseline = baseline is not None and baseline.get('status') == 'approved'
    for row in evidence if approved_baseline else ():
        if row.get('verification_state') == 'observed':
            for ident in row.get('requirement_ids', []):
                observed.setdefault(ident, set()).add(row['status'])
                if row.get('artifact_sha256'):
                    provenance.setdefault(ident, set()).add(row['artifact_sha256'])
    affected = set(changed_ids) if approved_baseline else set()
    invariant_failures = set()
    for row in (regression or {}).get('findings', []) if approved_baseline else ():
        parts = segments(row.get('path', ''))
        if row['state'] == 'unapproved_change' and len(parts) >= 2 and parts[0] == 'requirements':
            invariant_failures.add(parts[1])
    records = {row['id']: row for row in (baseline or {}).get('requirements', [])}
    records.update({row['id']: row for row in contract.get('requirements', [])})
    return [{'id': row['id'], 'state': ('conflicting' if {'pass', 'fail'} <= observed.get(row['id'], set())
                                     else 'observed_deviation' if row['id'] in invariant_failures or 'fail' in observed.get(row['id'], set())
                                     else 'suspected_deviation' if row['id'] in affected
                                     else 'unverified'),
             **({'artifact_hashes': sorted(provenance[row['id']])} if row['id'] in provenance else {})}
            for row in records.values()]
