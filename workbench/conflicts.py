"""Recognize mutually exclusive explicit clauses in Workbench preflight."""

from decimal import Decimal
import re
import unicodedata


MODES = (
    ('BACKEND_SCOPE', 'بک‌اند',
     {'no backend', 'frontend only', 'بدون بک اند', 'فقط فرانت اند'},
     {'backend required', 'backend is required', 'بک اند الزامی', 'بک اند الزامی است', 'پیاده سازی بک اند'}),
    ('THEME_SCOPE', 'حالت نمایش',
     {'dark only', 'dark theme only', 'فقط تم تاریک', 'فقط حالت تاریک'},
     {'light only', 'light theme only', 'فقط تم روشن', 'فقط حالت روشن'}),
    ('AVAILABILITY_SCOPE', 'اتصال شبکه',
     {'offline required', 'must work offline', 'فقط آفلاین', 'اجرای آفلاین الزامی است'},
     {'always online', 'online only', 'فقط آنلاین', 'اتصال دائم به اینترنت الزامی است'}),
    ('PERSISTENCE_SCOPE', 'ماندگاری داده',
     {'persistent data required', 'data must persist', 'ذخیره دائمی داده الزامی است'},
     {'no persistent data', 'ephemeral data only', 'بدون داده پایدار', 'بدون دادهٔ پایدار',
      'فقط داده موقت', 'فقط دادهٔ موقت'}),
)
BOUND = re.compile(r'([\w][\w -]{0,59})\s*(<=|>=|≤|≥)\s*([0-9]{1,12}(?:\.[0-9]{1,6})?)\s*([\w%]{1,20})')
EXAMPLE = re.compile(r'\b(?:example|examples|e\.g\.|sample)\b|(?:^|\s)(?:مثال|نمونه)(?:\s|:|$)')


def _clauses(text):
    """Keep unknown prose out of the rule engine."""
    for line in str(text or '').splitlines():
        normalized=unicodedata.normalize('NFC',line).replace('\u200c',' ')
        normalized=normalized.translate(str.maketrans('يكى٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹',
                                                      'یکی01234567890123456789'))
        if EXAMPLE.search(normalized.casefold()):
            continue
        line=' '.join(normalized.strip().removeprefix('- ').rstrip('.؛').split())
        if line:
            yield line


def conflict_findings(project):
    """Report exact contradictions with their source locations for human review."""
    locations=[('intent.constraints',project.get('constraints',''))]
    for requirement in project.get('requirements',[]):
        ident=requirement.get('id')
        if ident:
            locations.extend((f'{ident}.{field}',requirement.get(field,'')) for field in ('text','acceptance'))
    modes={}
    bounds={}
    for location,text in sorted(locations):
        for clause in _clauses(text):
            mode_clause=clause.casefold().replace('-',' ')
            for code,_,left,right in MODES:
                if mode_clause in left or mode_clause in right:
                    sides=modes.setdefault(code,({},{}))
                    sides[mode_clause in right].setdefault(location,clause)
            bound=BOUND.fullmatch(clause)
            if bound:
                metric,operator,raw,unit=bound.groups()
                # Only compare the narrowest applicable bounds using identical metric and unit labels.
                limits=bounds.setdefault((metric.rstrip().casefold(),unit),{})
                direction='minimum' if operator in ('>=','≥') else 'maximum'
                number=Decimal(raw)
                previous=limits.get(direction)
                if previous is None or (number>previous[0] if direction=='minimum' else number<previous[0]):
                    limits[direction]=(number,location,clause)

    def warning(code, message, evidence):
        sources=[{'location':location,'clause':clause} for location,clause in evidence]
        return {'code':code,'severity':'warning','message':message,'location':sources[0]['location'],
                'action':'این دو گزاره را بررسی کنید.','sources':sources}

    findings=[]
    for code,title,_,_ in MODES:
        left,right=modes.get(code,({},{}))
        if left and right:
            findings.append(warning(code,f'دو الزام صریح دربارهٔ {title} با هم ناسازگارند.',
                                    [next(iter(left.items())),next(iter(right.items()))]))
    for (metric,unit),limits in sorted(bounds.items()):
        low=limits.get('minimum')
        high=limits.get('maximum')
        if low and high and low[0]>high[0]:
            findings.append(warning('NUMERIC_BOUND_CONFLICT',
                                    f'حداقلِ «{metric}» از حداکثر آن بیشتر است ({unit}).',
                                    [low[1:],high[1:]]))
    return findings
