"""Session-only provider settings and HTTP transport."""

import json
import os
import urllib.error
import urllib.request
from threading import RLock
from urllib.parse import urlparse

from atlas.vault_acquire import online_allowed

from .common import safe_header_value

DEFAULT_PROVIDER_BASE='https://api.openai.com/v1'
AI_PROVIDER_LOCK=RLock()
AI_SESSION_PROVIDER=None
AI_TEST_REQUEST='Connection test only. Return JSON with an ok field set to true.'


def provider_base(value):
    if (not isinstance(value,str) or len(value)>1000 or
        any(char.isspace() or ord(char)<32 or char=='\\' for char in value)):
        raise ValueError('Invalid provider endpoint')
    base=value.rstrip('/')
    if base.endswith('/chat/completions'):
        base=base.removesuffix('/chat/completions').rstrip('/')
    try:
        url=urlparse(base)
        port=url.port
    except ValueError:
        raise ValueError('Invalid provider endpoint') from None
    if (not url.hostname or url.username or url.password or url.params or url.query or url.fragment or
        not (url.scheme=='https' or (url.scheme=='http' and port and url.hostname in ('127.0.0.1','localhost','::1')))):
        raise ValueError('Use HTTPS or an explicit local HTTP endpoint without credentials or query parameters.')
    return base


def local_provider(base):
    url=urlparse(base)
    return url.hostname in ('127.0.0.1','localhost','::1') and url.port is not None


def provider_enabled(key,model,base):
    return bool(model and (key or local_provider(base)) and _provider_allowed(base))


def _provider_allowed(endpoint):
    if online_allowed():
        return True
    url=urlparse(endpoint)
    return url.scheme=='http' and url.hostname=='127.0.0.1' and url.port is not None


def configure_provider(data):
    global AI_SESSION_PROVIDER
    if set(data)!={'base_url','model','api_key'}:
        raise ValueError('Base URL, model and API key are required')
    model=data['model']
    key=data['api_key']
    base=provider_base(data['base_url'])
    if not isinstance(model,str) or not model.strip() or len(model)>200 or any(ord(c)<32 for c in model):
        raise ValueError('Enter a valid model identifier')
    if (not isinstance(key,str) or (not key and not local_provider(base)) or len(key)>4096 or
        any(not 33<=ord(char)<=126 for char in key)):
        raise ValueError('Enter a valid API key')
    if key and (key in model or key in base):
        raise ValueError('Keep credentials out of the endpoint and model fields')
    with AI_PROVIDER_LOCK:
        AI_SESSION_PROVIDER=(key,model.strip(),base)


def reset_provider():
    global AI_SESSION_PROVIDER
    with AI_PROVIDER_LOCK:
        AI_SESSION_PROVIDER=None


def provider_configuration():
    with AI_PROVIDER_LOCK:
        current=AI_SESSION_PROVIDER
    if current is not None:
        return (*current,'session')
    key=os.getenv('IW_AI_API_KEY','')
    model=os.getenv('IW_AI_MODEL','').strip()
    base=provider_base(os.getenv('IW_AI_BASE_URL',DEFAULT_PROVIDER_BASE))
    if key and (key in model or key in base):
        raise ValueError('Keep credentials out of the endpoint and model fields')
    return key,model,base,'environment' if provider_enabled(key,model,base) else 'unconfigured'


def provider_status():
    try:
        key,model,base,source=provider_configuration()
    except ValueError:
        return {'enabled':False,'model':'','base_url':DEFAULT_PROVIDER_BASE,
                'endpoint':'','source':'unconfigured','configuration_error':True}
    return {'enabled':provider_enabled(key,model,base),'model':model,'base_url':base,
            'endpoint':base+'/chat/completions','source':source}


def test_provider_connection():
    key,model,base,_=provider_configuration()
    if not provider_enabled(key,model,base):
        raise ValueError('Configure the AI provider first')
    payload={'model':model,'messages':[{'role':'user','content':AI_TEST_REQUEST}]}
    result=ask_provider(base+'/chat/completions',key,json.dumps(payload).encode('utf-8'))
    if result.get('ok') is not True:
        raise ValueError('The provider responded, but did not return the expected connection test result')
    return {'connected':True,'model':model,'endpoint':base+'/chat/completions'}

class NoProviderRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def ask_provider(endpoint, key, payload):
    if not _provider_allowed(endpoint):
        raise ValueError('External AI providers are disabled in air-gapped mode')
    headers={'Content-Type':'application/json'}
    if key:
        headers['Authorization']='Bearer '+safe_header_value(key)
    request=urllib.request.Request(endpoint,data=payload,method='POST',headers=headers)
    try:
        handlers=[NoProviderRedirect()]
        if not online_allowed():
            handlers.append(urllib.request.ProxyHandler({}))
        with urllib.request.build_opener(*handlers).open(request,timeout=25) as response:
            data = response.read(512*1024+1)
        if len(data)>512*1024:
            raise ValueError('Provider response exceeded 512 KiB')
        body = json.loads(data)
        answer = body['choices'][0]['message']['content'].strip()
        if answer.startswith('```') and answer.endswith('```'):
            answer = answer[3:-3].removeprefix('json').strip()
        result = json.loads(answer)
        if not isinstance(result,dict):
            raise ValueError('Invalid review object')
        return result
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        raise ValueError(f'AI provider returned HTTP {status}') from None
    except (OSError,TimeoutError):
        raise ValueError('AI provider connection failed or timed out') from None
    except (AttributeError,IndexError,KeyError,TypeError,ValueError):
        raise ValueError('AI provider returned invalid or oversized JSON') from None
