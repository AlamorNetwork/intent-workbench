"""Explicit acquisition of pinned documentation from supported public origins."""

from contextlib import closing
from http.client import HTTPSConnection
import os
from pathlib import Path
import re
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urlsplit

from .catalog import require
from .vault import MAX_DOCUMENT, fingerprint, source_manifest


ORIGINS = {'docs.python.org','doc.rust-lang.org','go.dev','www.sqlite.org','www.w3.org',
           'html.spec.whatwg.org','raw.githubusercontent.com','developer.mozilla.org',
           'spec.openapis.org'}
HASH = re.compile(r'[a-f0-9]{64}')
RANGE = re.compile(r'bytes (\d+)-(\d+)/(\d+)')
_ORIGIN_LOCK = Lock()
_LAST_REQUEST = {}


def online_allowed():
    return os.getenv('ATLAS_AIR_GAPPED','').casefold() not in ('1','true','yes')


def _wait_for_origin(host):
    with _ORIGIN_LOCK:
        now=monotonic()
        start=max(now,_LAST_REQUEST.get(host,now-1)+1)
        _LAST_REQUEST[host]=start
    if start>now:
        sleep(start-now)


def acquire(manifest, cache, *, online=False):
    require(online and online_allowed(),'Network acquisition is disabled')
    manifest=source_manifest(manifest)
    expected=manifest.get('sha256')
    require(isinstance(expected,str) and HASH.fullmatch(expected),'Pin a SHA-256 checksum first')
    require(isinstance(manifest.get('url'),str),'Approved source URL is required')
    url=urlsplit(manifest['url'])
    require(url.scheme=='https' and url.hostname in ORIGINS and url.port in (None,443)
            and url.username is None and url.password is None and not url.query and not url.fragment,
            'Source URL is outside supported documentation origins')
    if url.hostname=='raw.githubusercontent.com':
        require(re.fullmatch(r'/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[0-9a-f]{40}/[^?#]+',url.path),
                'Git documentation must use an immutable commit URL')
    cache=Path(cache).resolve()
    cache.mkdir(parents=True,exist_ok=True)
    partial=cache/(expected+'.partial')
    complete=cache/expected
    require(partial.resolve()==partial and complete.resolve()==complete,'Cache entry points to another path')
    if complete.is_file():
        with complete.open('rb') as stream:
            data=stream.read(MAX_DOCUMENT+1)
        require(len(data)<=MAX_DOCUMENT and fingerprint(data)==expected,'Cached source checksum mismatch')
        return data
    offset=partial.stat().st_size if partial.is_file() else 0
    require(offset<=MAX_DOCUMENT,'Partial source exceeds the size limit')
    if offset:
        with partial.open('rb') as stream:
            cached=stream.read(MAX_DOCUMENT+1)
        if fingerprint(cached)==expected:
            partial.replace(complete)
            return cached
    headers={'Accept-Encoding':'identity','User-Agent':'Atlas Documentation Acquisition','Connection':'close'}
    if offset:
        headers['Range']=f'bytes={offset}-'
    _wait_for_origin(url.hostname)
    with closing(HTTPSConnection(url.hostname,443,timeout=10)) as connection:
        connection.request('GET',url.path or '/',headers=headers)
        response=connection.getresponse()
        require(response.status in (200,206),f'Document origin returned HTTP {response.status}')
        if response.status==206:
            bounds=RANGE.fullmatch(response.getheader('Content-Range',''))
            require(offset and bounds and int(bounds[1])==offset and
                    offset<=int(bounds[2])<int(bounds[3])<=MAX_DOCUMENT,'Invalid resume response')
        else:
            offset=0
        with partial.open('ab' if offset else 'wb') as stream:
            remaining=MAX_DOCUMENT-offset
            while chunk:=response.read(min(32768,remaining+1)):
                require(len(chunk)<=remaining,'Document exceeds its size limit')
                stream.write(chunk)
                remaining-=len(chunk)
    with partial.open('rb') as stream:
        result=stream.read(MAX_DOCUMENT+1)
    require(len(result)<=MAX_DOCUMENT and fingerprint(result)==expected,
            'Document is incomplete or checksum differs; previous snapshots remain usable')
    partial.replace(complete)
    return result
