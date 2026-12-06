"""Portable knowledge packs with license and integrity checks."""

import base64
import hmac
import re

from .catalog import canonical, digest, require
from .vault import MAX_DOCUMENT, MAX_PACK, source_manifest


def _signature(snapshot, key):
    require(isinstance(key,bytes) and len(key)>=32,'Pack verification requires a trusted key of at least 32 bytes')
    return hmac.digest(key,snapshot.encode('ascii'),'sha256').hex()


def _redistributable(manifest):
    source_manifest(manifest)
    require(manifest['visibility']=='public' and manifest['permissions']['redistribute'],
            f"{manifest['id']}: redistribution is not approved")


def export_bundle(vault, snapshot=None, *, pack='core', key=None):
    pin=vault.snapshot(snapshot,pack=pack)
    sources=[]
    for metadata in pin['sources']:
        _redistributable(metadata)
    for doc in vault.documents(pin,pin['sources']):
        metadata=doc['manifest']
        sources.append({'manifest':metadata,'original_base64':base64.b64encode(doc['original']).decode('ascii'),
                        'passages':doc['passages']})
    result={'bundle_schema':'1.0','snapshot':pin,'sources':sources}
    if key is not None:
        result['signature']={'algorithm':'hmac-sha256','value':_signature(pin['id'],key)}
    return result


def import_bundle(vault, bundle, *, key=None):
    require(isinstance(bundle,dict) and bundle.get('bundle_schema')=='1.0','Unsupported pack bundle schema')
    pin=bundle.get('snapshot')
    require(isinstance(pin,dict) and set(pin)=={'id','schema','pack','version','dependencies','sources'}
            and pin['schema']=='1.0','Invalid pack manifest')
    snapshot=digest({k:v for k,v in pin.items() if k!='id'})
    require(snapshot==pin['id'],'Bundle manifest checksum mismatch')
    signature=bundle.get('signature')
    if signature is not None:
        require(isinstance(signature,dict) and signature.get('algorithm')=='hmac-sha256'
                and isinstance(signature.get('value'),str)
                and re.fullmatch(r'[a-f0-9]{64}',signature['value'])
                and hmac.compare_digest(signature['value'],_signature(snapshot,key)),
                'Invalid bundle signature')
    else:
        require(key is None,'A signed bundle is required by this verification policy')
    entries=bundle.get('sources')
    require(isinstance(entries,list) and 0<len(entries)<=250,'Invalid bundle sources')
    total=0
    sources=[]
    for item in entries:
        require(isinstance(item,dict),'Invalid bundled document')
        metadata=item.get('manifest')
        _redistributable(metadata)
        encoded=item.get('original_base64')
        require(isinstance(encoded,str) and len(encoded)<=4*((MAX_DOCUMENT+2)//3),
                'Invalid original document encoding')
        try:
            original=base64.b64decode(encoded,validate=True)
        except (ValueError,TypeError) as error:
            raise ValueError('Invalid original document encoding') from error
        total+=len(original)
        require(total<=MAX_PACK,'Bundle exceeds its size limit')
        sources.append({'manifest':metadata,'original':original,'passages':item.get('passages')})
    installed=vault.install(pin['pack'],pin['version'],sources,dependencies=pin['dependencies'],expected=snapshot)
    return {'snapshot':installed,'authenticity':'trusted-key-verified' if signature is not None else 'unsigned'}
