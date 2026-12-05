"""HTTP endpoints for ai."""

from ..ai_provider import (
    configure_provider,
    provider_status,
    reset_provider,
    test_provider_connection,
)
from ..ai_review import REVIEW_DIMENSIONS, execute_review, review_payload
from ..contracts import portable_contract
from ..storage import MUTATIONS, read_project, save_project

def get_project_review(request, match):
    p=read_project(match.group(1))
    return request.send(200,{**provider_status(),
                          'fields':list(portable_contract(p)),'dimensions':REVIEW_DIMENSIONS,
                          'reports':list(reversed(p.get('_reviews',[])))})


def get_settings(request, _match):
    return request.send(200,provider_status())


def get_capabilities(request, _match):
    status=provider_status()
    return request.send(200,{'ai_enabled':status['enabled'],'model':status['model']})


def update_settings(request, match):
    path=match.string
    if (request.headers.get_content_type()!='application/json' or
        request.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none')):
        raise ValueError('AI settings require a same-origin JSON request')
    data=request.json_body()
    if not isinstance(data,dict):
        raise ValueError('Expected AI settings object')
    if path=='/api/ai-settings':
        configure_provider(data)
        return request.send(200,provider_status())
    if data.get('confirm') is not True:
        raise ValueError('Explicit confirmation required')
    if path=='/api/ai-settings/reset':
        reset_provider()
        return request.send(200,provider_status())
    return request.send(200,test_provider_connection())


def review_project(request, match):
    if request.headers.get('Sec-Fetch-Site') not in (None,'same-origin','none'):
        raise ValueError('AI review requires a same-origin request')
    if request.headers.get_content_type() != 'application/json':
        raise ValueError('JSON body required')
    data=request.json_body()
    if not isinstance(data,dict):
        raise ValueError('Expected a JSON object')
    pid, action, step = match.groups()
    mode = 'analyze' if action=='analyze' else 'review'
    if step=='decision':
        with MUTATIONS:
            p=read_project(pid)
            index=data.get('index')
            decision=data.get('decision')
            for report in p.get('_reviews',[]):
                if (report['id']==data.get('id') and type(index) is int and
                    0<=index<len(report['findings']) and decision in ('draft','rejected')):
                    report['findings'][index]['decision']=decision
                    save_project(p)
                    return request.send(200,report)
            raise ValueError('Unknown finding or invalid decision')
    p=read_project(pid)
    if step=='preview':
        preview,_,_=review_payload(p,data,mode)
        return request.send(200,preview)
    report=execute_review(p,data,mode)
    if action=='audit-ai':
        return request.send(200,{'review':report,'model':report['model'],'advisory':True})
    return request.send(200,report)


GET = (
    ('/api/projects/([a-f0-9]{32})/ai-review', get_project_review),
    ('/api/ai-settings', get_settings),
    ('/api/capabilities', get_capabilities),
)

POST = (
    ('/api/ai-settings', update_settings),
    ('/api/ai-settings/test', update_settings),
    ('/api/ai-settings/reset', update_settings),
    ('/api/projects/([a-f0-9]{32})/(ai-review|audit-ai|analyze)(?:/(preview|decision))?', review_project),
)
