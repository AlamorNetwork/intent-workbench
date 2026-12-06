"""Stage pinned PyPI release metadata in an independent catalog snapshot."""

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPSConnection, HTTPException
import re
from urllib.parse import quote

from .catalog import require, review_update, strict_json
from .vault_acquire import online_allowed


PACKAGES = {'django','fastapi','flask','numpy','pandas','pytest','sqlalchemy','starlette'}
BODY_LIMIT = 512 * 1024


def fetch_release(package, version):
    require(online_allowed(),'Network acquisition is disabled')
    connection=HTTPSConnection('pypi.org',timeout=10)
    try:
        connection.request('GET',f'/pypi/{package}/{quote(version,safe="")}/json',
                           headers={'Accept':'application/json'})
        response=connection.getresponse()
        require(response.status==200,f'PyPI returned HTTP {response.status}')
        raw=response.read(BODY_LIMIT+1)
        require(len(raw)<=BODY_LIMIT,'PyPI response exceeds its size limit')
        return raw
    except HTTPException as error:
        raise ValueError('Could not read the pinned PyPI release') from error
    finally:
        connection.close()


def stage_pypi(current, package, version):
    """Fetch metadata only. The previous catalog remains usable on failure."""
    require(package in PACKAGES,'Unknown package for the PyPI source adapter')
    record=next((row for row in current['records'] if row['id']==package),None)
    require(record is not None,'The package is absent from the pinned catalog')
    require(isinstance(version,str) and re.fullmatch(r'[0-9][a-zA-Z0-9._+!\-]{0,79}',version),
            'An explicit package release version is required')
    raw=fetch_release(package,version)
    document=strict_json(raw.decode('utf-8'))
    info=document.get('info') if isinstance(document,dict) else None
    require(isinstance(info,dict) and isinstance(info.get('name'),str) and
            info['name'].casefold()==package and info.get('version')==version,
            'PyPI response does not match the selected package and release')
    python=info.get('requires_python')
    require(python in (None,'') or (isinstance(python,str) and
            re.fullmatch(r'[0-9a-zA-Z.*<>=!,~+_ \-]{1,200}',python)),
            'Unexpected Python version metadata')
    fingerprint=sha256(raw).hexdigest()
    ident=f'pypi-{package}-{fingerprint[:16]}'
    require(all(row['id']!=ident for row in current['sources']),
            'This exact release snapshot is already present')
    candidate=deepcopy(current)
    candidate['sources'].append({
        'id':ident,'title':f'PyPI metadata for {package} {version}','authority':'PyPI',
        'version':version,'license':'unknown','retrieval':'verified','redistributable':False,
        'url':f'https://pypi.org/project/{package}/{quote(version,safe="")}/','role':'reference',
        'verified_on':datetime.now(timezone.utc).date().isoformat(),'snapshot_sha256':fingerprint,
        'review_scope':'registry-metadata',
    })
    revised=next(row for row in candidate['records'] if row['id']==package)
    revised['revision']+=1
    revised['claims'].append({'text':f'PyPI release {version} declares Python requirement {python or "unknown"}.',
                              'sources':[ident]})
    releases=revised.setdefault('profile',{}).setdefault('release_metadata',{})
    releases[version]={'requires_python':python or None,'source_id':ident}
    candidate['version']=f"{current['version']}+pypi.{fingerprint[:12]}"
    return {'candidate':candidate,'review':review_update(current,candidate)}
