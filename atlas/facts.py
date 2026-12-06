"""Extract explicit, bounded fact proposals from one statement per line."""

import re
import unicodedata

from .catalog import LAYERS, require
from .engine import CONSTRAINT_DIMENSIONS, constraint_conflicts


PHRASES={
    'offline required':('offline',True),
    'must work offline':('offline',True),
    'اجرای آفلاین الزامی است':('offline',True),
    'بدون اینترنت کار کند':('offline',True),
    'no backend':('custom_server',False),
    'بدون بک‌اند':('custom_server',False),
    'backend required':('custom_server',True),
    'بک‌اند الزامی است':('custom_server',True),
    'public api required':('public_api',True),
    'no public api':('public_api',False),
    'رابط عمومی لازم است':('public_api',True),
    'no persistent data':('persistent_data',False),
    'persistent data required':('persistent_data',True),
    'دادهٔ پایدار لازم است':('persistent_data',True),
    'transactions required':('transactions',True),
    'handles sensitive data':('sensitive_data',True),
}
HARD_RULE=re.compile(r'([a-z]+) ([a-z]+) must be ([a-z0-9._-]+(?: or [a-z0-9._-]+)*)')
BUDGET=re.compile(r'budget <= ([0-9]{1,10}) ([a-z]{3})')


def propose_facts(text):
    require(isinstance(text,str) and len(text)<=10000,'Fact input exceeds 10,000 characters')
    stated={}
    constraints=[]
    budgets=[]
    unresolved=[]
    for line,raw in enumerate(text.splitlines(),1):
        phrase=' '.join(unicodedata.normalize('NFC',raw).strip().rstrip('.؛').casefold().split())
        if not phrase:
            continue
        if phrase in PHRASES:
            fact,value=PHRASES[phrase]
            stated.setdefault(fact,{}).setdefault(value,[]).append(line)
            continue
        rule=HARD_RULE.fullmatch(phrase)
        if rule and rule[1] in LAYERS and rule[2] in CONSTRAINT_DIMENSIONS:
            constraints.append({'layer':rule[1],'dimension':rule[2],'allow':rule[3].split(' or ')})
            continue
        budget=BUDGET.fullmatch(phrase)
        if budget:
            budgets.append({'line':line,'maximum':int(budget[1]),'currency':budget[2].upper(),
                            'status':'requires-cost-evidence'})
            continue
        unresolved.append({'line':line,'text':raw})
    facts={fact:next(iter(values)) for fact,values in stated.items() if len(values)==1}
    return {'state':'proposed',
            'facts':facts,'constraints':constraints,'budgets':budgets,
            'conflicts':[{'fact':fact,'true_at':values[True],'false_at':values[False]}
                         for fact,values in stated.items() if len(values)>1],
            'hard_conflicts':constraint_conflicts({'facts':facts,'constraints':constraints}),
            'unresolved':unresolved}
