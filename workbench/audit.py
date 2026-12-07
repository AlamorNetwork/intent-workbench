"""Deterministic contract validation and requirement traceability."""

from graphlib import CycleError, TopologicalSorter

from .conflicts import conflict_findings

from .contracts import LINKS
from .models import CATEGORIES, REFERENCE_MODES, task_issues
from .storage import existing_upload

def traceability(project):
    items = {kind: {item['id']: item for item in project.get(kind, []) if item.get('id')}
             for kind in LINKS}
    related = {ident: {kind: set() for kind in LINKS if kind != 'requirements'}
               for ident in items['requirements']}
    issues = []
    for kind, mapping in LINKS.items():
        for ident, item in items[kind].items():
            for field, target in mapping.items():
                values = item.get(field, [])
                for link in values:
                    if link not in items[target]:
                        issues.append({'kind':kind, 'id':ident, 'message':f'{field}: unknown {link}'})
                    elif kind == 'requirements' and target == 'references':
                        related[ident][target].add(link)
                    elif kind != 'requirements' and target == 'requirements':
                        related[link][kind].add(ident)
                if kind in ('journeys','tasks') and target == 'requirements' and not values:
                    issues.append({'kind':kind, 'id':ident, 'message':'No linked requirement'})
    rows = []
    for ident, req in items['requirements'].items():
        links = {kind: sorted(values) for kind, values in related[ident].items()}
        criteria = req.get('acceptance','')
        gaps = [kind for kind, values in links.items() if not values]
        if not criteria.strip() or criteria.strip() == 'NOT_SPECIFIED':
            gaps.append('acceptance')
        rows.append({'id':ident, 'title':req.get('title',''), 'links':links, 'acceptance':criteria,
                     'gaps':gaps, 'coverage':'complete' if not gaps else 'partial' if len(gaps)<5 else 'missing'})
    result={'rows':rows,'issues':issues}
    if 'trace_links' in project:
        result['typed_links']=project['trace_links']
    return result

def reference_mode(r):
    return r.get('mode') if r.get('mode') in REFERENCE_MODES else 'inspiration'

def contract_audit(p):
    """Conservative, deterministic preflight; not a semantic or visual understanding engine."""
    issues=[]
    def add(code,severity,message,location,action=''):
        issues.append(dict(code=code,severity=severity,message=message,location=location,action=action))
    if not str(p.get('title','')).strip():add('PROJECT_TITLE','blocker','نام پروژه خالی است.','intent.title')
    if not str(p.get('summary','')).strip():add('PROJECT_SUMMARY','blocker','شرح هدف محصول ضروری است.','intent.summary')
    reqs=p.get('requirements',[])
    if not reqs:add('NO_REQUIREMENTS','blocker','هیچ نیازمندی ثبت نشده است.','requirements')
    ids=set()
    for i,r in enumerate(reqs):
        rid=r.get('id') or f'row-{i+1}'
        if rid in ids:add('DUPLICATE_ID','blocker',f'شناسه تکراری: {rid}','requirements')
        ids.add(rid)
        if not str(r.get('text','')).strip():add('EMPTY_REQUIREMENT','blocker',f'{rid}: شرح نیازمندی خالی است.',rid)
        if r.get('category') not in CATEGORIES:add('UNKNOWN_CATEGORY','warning',f'{rid}: حوزه ناشناخته.',rid)
        if not str(r.get('acceptance','')).strip():add('MISSING_ACCEPTANCE','blocker',f'{rid}: معیار پذیرش مشخص نشده است.',rid)
        ref_ids={x.get('id') for x in p.get('references',[])}
        for refid in r.get('reference_ids',[]):
            if refid not in ref_ids:add('BROKEN_REFERENCE_LINK','warning',f'{rid}: تصویر/مرجع {refid} در پروژه وجود ندارد.',rid)
        if r.get('source') in ('inferred','unspecified') and r.get('policy')=='locked':add('LOCKED_INFERENCE','warning',f'{rid}: نیازمندی حدسی با سیاست ثابت؛ تأیید انسانی توصیه می‌شود.',rid)
    dependencies={req['id']:list(dict.fromkeys(dependency for dependency in req.get('dependencies',[])
                  if dependency in ids)) for req in reqs if req.get('id')}
    for req in reqs:
        rid=req.get('id','')
        for dependency in req.get('dependencies',[]):
            if dependency not in ids:
                add('BROKEN_REQUIREMENT_DEPENDENCY','warning',
                    f'{rid}: نیازمندی وابستهٔ {dependency} در قرارداد نیست.',rid)
    try:
        TopologicalSorter(dependencies).prepare()
    except CycleError as error:
        cycle=' → '.join(error.args[1])
        add('CIRCULAR_REQUIREMENT_DEPENDENCY','warning',
            f'وابستگی دوری میان نیازمندی‌ها: {cycle}','requirements')
    coverage=traceability(p)
    for row in coverage['rows']:
        if 'tasks' in row['gaps'] and 'journeys' in row['gaps']:
            add('NO_ACCEPTANCE_TRACE','info',
                f"{row['id']}: وظیفه یا مسیر تست مرتبط ثبت نشده است.",row['id'])
    refs=p.get('references',[])
    for ref in refs:
        rid=ref.get('id','REF');mode=reference_mode(ref)
        if ref.get('filename') and not ((image_path := existing_upload(p['id'],ref['filename'])) and image_path.is_file()):
            add('ATTACHED_IMAGE_MISSING','warning',f'{rid}: نام فایل تصویر ثبت است اما فایل پیدا نشد.',rid)
        if not ref.get('filename') and ref.get('url'):
            add('REFERENCE_URL_ONLY','info',f'{rid}: لینک مرجع موجود است اما تصویر محلی ضمیمه نشده. برای مشاهده و Export آفلاین تصویر را آپلود کن.',rid)
        if mode=='strict' and not str(ref.get('preserve','')).strip():
            add('STRICT_NO_PRESERVE','blocker',f'{rid}: برای مرجع دقیق باید ویژگی‌های الزام‌آور را تعیین کنی.',rid)
        if mode in ('structure','strict') and not str(ref.get('notes','')).strip():
            add('REFERENCE_UNDESCRIBED','warning',f'{rid}: نقش مرجع تعیین شده ولی شرح بصری خالی است.',rid)
        if not ref.get('filename') and not ref.get('url') and ref.get('availability') not in ('mentioned_only','unavailable'):
            add('REFERENCE_MISSING','warning',f'{rid}: منبع مرجع دردسترس نیست.',rid)
        if mode=='inspiration':
            add('INTENTIONAL_INSPIRATION','info',f'{rid}: تصویر صرفاً الهام است و تفاوتش با نیازمندی‌های صریح تعارض محسوب نمی‌شود.',rid)
    if not p.get('bank',{}).get('skills'):add('NO_SKILLS_SELECTED','warning','هیچ Skill برای پروژه انتخاب نشده؛ بانک ابزار را بررسی کن.','bank.skills')
    if not p.get('bank',{}).get('roles'):add('NO_ROLES_SELECTED','warning','هیچ نقش تخصصی انتخاب نشده؛ نقش‌های مناسب را بررسی کن.','bank.roles')
    for scr in p.get('screens',[]):
        sid=scr.get('id','UI')
        if not scr.get('name','').strip() or not scr.get('purpose','').strip():add('VISUAL_SCREEN_INCOMPLETE','warning',f'{sid}: نام یا هدف صفحه مشخص نیست.',sid)
        if not scr.get('layout','').strip() or not scr.get('components','').strip():add('VISUAL_DETAILS_MISSING','warning',f'{sid}: چیدمان یا اجزای اصلی صفحه ناقص است.',sid)
        if not scr.get('acceptance','').strip():add('VISUAL_ACCEPTANCE_MISSING','warning',f'{sid}: معیار ارزیابی بصری مشخص نشده است.',sid)
        if scr.get('role')=='required' and not scr.get('layout','').strip():add('VISUAL_LAYOUT_MISSING','blocker',f'{sid}: چیدمان صفحه الزامی است ولی مشخص نشده.',sid)
    for problem in task_issues(p.get('tasks',[]),p.get('requirements',[])):
        add('TASK_PLAN_WARNING','warning',problem,'tasks')
    for journey in p.get('journeys',[]):
        jid=journey.get('id','UAT')
        if not journey.get('name','').strip() or not journey.get('preconditions','').strip():add('JOURNEY_DETAILS_MISSING','warning',f'{jid}: نام یا پیش‌شرط مسیر تست مشخص نیست.',jid)
        if not journey.get('steps','').strip() or not journey.get('expected','').strip():add('JOURNEY_INCOMPLETE','warning',f'{jid}: مراحل یا نتیجه مورد انتظار ناقص است.',jid)
        if journey.get('status')=='fail':add('UAT_FAILURE','warning',f'{jid}: تست پذیرش کاربر شکست خورده؛ برای تحویل نهایی بررسی شود.',jid)
    if not p.get('journeys') and reqs:add('NO_USER_JOURNEYS','warning','تست مسیر کاربر ثبت نشده؛ حداقل مسیرهای حیاتی را تعریف کن.','journeys')
    if any(r.get('category') in ('ui','ux') for r in reqs) and not p.get('screens'):
        add('NO_SCREEN_SPEC','warning','نیازمندی UI/UX هست ولی مشخصات صفحه‌به‌صفحه ثبت نشده است.','screens')
    issues.extend(conflict_findings(p))
    for question in p.get('questions',[]):
        add('OPEN_QUESTION','info',question['text'],question['id'])
    if p.get('artifacts'):
        from .portable_artifacts import artifact_states
        for item in artifact_states(p):
            add('ARTIFACT_'+item['state'].upper(),'warning',
                f'{item["id"]}: وضعیت مدرک {item["state"]}',item['id'])
    return dict(summary={v:sum(x['severity']==v for x in issues) for v in ('blocker','warning','info')},issues=issues,
                ready_for_approval=not any(x['severity']=='blocker' for x in issues),
                method='Deterministic validation only; no automatic interpretation of image pixels or true semantic contradictions.')
