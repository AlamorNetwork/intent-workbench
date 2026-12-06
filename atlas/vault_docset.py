"""Read Dash-compatible documentation directories as individual HTML originals."""

from contextlib import closing
import re
import sqlite3
from urllib.parse import unquote, urlsplit

from .catalog import require, workspace_file
from .vault import MAX_DOCUMENT, MAX_PACK, fingerprint


def _indexed_paths(index):
    require(index.is_file() and 0<index.stat().st_size<=MAX_DOCUMENT,'Invalid DocSet index size')
    try:
        with closing(sqlite3.connect(index.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA query_only=ON')
            row=db.execute("SELECT sql FROM sqlite_master WHERE name='searchIndex' AND type='table'").fetchone()
            require(row and row[0] and re.match(r'^CREATE\s+TABLE\s',row[0],re.I),
                    'DocSet index requires an ordinary searchIndex table')
            columns=db.execute('PRAGMA table_xinfo(searchIndex)').fetchall()
            require(any(name.casefold()=='path' and affinity.upper()=='TEXT' and not hidden
                        for _,name,affinity,_,_,_,hidden in columns),'DocSet requires a stored path column')
            rows=db.execute('SELECT path FROM searchIndex LIMIT 10001').fetchall()
    except sqlite3.DatabaseError as error:
        raise ValueError('Malformed DocSet search index') from error
    require(0<len(rows)<=10000,'DocSet index must contain 1 to 10000 entries')
    paths=set()
    for (url,) in rows:
        require(isinstance(url,str) and 0<len(url)<=2048,'Invalid DocSet index path')
        parsed=urlsplit(url)
        path=unquote(parsed.path,errors='strict')
        require(not (parsed.scheme or parsed.netloc or parsed.query) and 0<len(path)<=200
                and all(part not in ('','.','..') for part in path.split('/'))
                and not any(ord(char)<32 or char in '\\:#<>|?*' for char in path),
                'DocSet paths must refer to local indexed HTML pages')
        if path.casefold().endswith(('.html','.htm')):
            paths.add(path)
    require(0<len(paths)<=250,'DocSet must contain 1 to 250 distinct indexed HTML pages')
    return sorted(paths)


def read_docset(root, manifest):
    index=workspace_file('Contents/Resources/docSet.dsidx',workspace=root)
    documents=workspace_file('Contents/Resources/Documents',workspace=root)
    total=0
    for relative in _indexed_paths(index):
        source=workspace_file(relative,workspace=documents)
        require(source.is_file(),'Indexed DocSet page is missing')
        with source.open('rb') as stream:
            original=stream.read(MAX_DOCUMENT+1)
        total+=len(original)
        require(0<len(original)<=MAX_DOCUMENT and total<=MAX_PACK,'DocSet exceeds the pack size limit')
        checksum=fingerprint(relative.encode('utf-8'))[:16]
        metadata={**manifest,'id':manifest['id'][:63]+'-'+checksum,'format':'html','docset_path':relative}
        yield metadata,original
