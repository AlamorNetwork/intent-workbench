"""Content-addressed, transactional storage for offline Atlas packs."""

from contextlib import closing, contextmanager
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

from .catalog import canonical, digest, require, strict_json


MAX_DOCUMENT = 4 * 1024 * 1024
MAX_PACK = 32 * 1024 * 1024
SLUG = re.compile(r'[a-z][a-z0-9-]{0,79}')
SCHEMA = """
CREATE TABLE IF NOT EXISTS blobs (hash TEXT PRIMARY KEY, content BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots (id TEXT PRIMARY KEY, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources (
    snapshot TEXT NOT NULL REFERENCES snapshots(id),
    id TEXT NOT NULL,
    blob TEXT NOT NULL REFERENCES blobs(hash),
    passages TEXT NOT NULL,
    PRIMARY KEY (snapshot, id)
);
CREATE TABLE IF NOT EXISTS installed (
    pack TEXT PRIMARY KEY,
    snapshot TEXT NOT NULL REFERENCES snapshots(id)
);
CREATE TABLE IF NOT EXISTS embeddings (
    model TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    vector TEXT NOT NULL,
    PRIMARY KEY (model, text_hash)
);
"""


def fingerprint(content):
    return sha256(content).hexdigest()


def identifier(value, label):
    require(isinstance(value, str) and SLUG.fullmatch(value), f'Invalid {label}')
    return value


def source_manifest(manifest):
    require(isinstance(manifest, dict), 'Source metadata must be an object')
    identifier(manifest.get('id'), 'source ID')
    fields = ('version','title','license','attribution','format','language','domain')
    metadata={'id','visibility','permissions','kind','url','sha256','passages_sha256',
              'verified_on','acquired_on','stale_after_days','eol','docset_path','license_url'}
    require(manifest.keys()<=set(fields)|metadata,'Unknown source metadata field')
    for field in fields:
        require(isinstance(manifest.get(field), str) and 0 < len(manifest[field].strip()) <= 500,
                f'Source metadata requires {field}')
    require(manifest.get('visibility') in ('private','public'), 'Source visibility is required')
    require(isinstance(manifest.get('permissions'), dict), 'Source permissions are required')
    require(set(manifest['permissions']) == {'acquire','index','derive','redistribute'}
            and all(type(value) is bool for value in manifest['permissions'].values()),
            'Source requires explicit acquisition, indexing, derivative and redistribution permissions')
    require(manifest['license'].strip().casefold() not in
            ('unknown','noassertion','unspecified','not specified','unverified'),
            'Source permission does not allow acquisition and normalization')
    require(all(manifest['permissions'][flag] for flag in ('acquire','index','derive')),
            'Source permission does not allow acquisition and normalization')
    if 'kind' in manifest:
        require(manifest['kind'] in ('normative','guidance','benchmark','inference'),'Invalid source kind')
    for field in ('url','license_url'):
        if field not in manifest:
            continue
        require(isinstance(manifest[field],str),'Invalid source URL')
        url=urlsplit(manifest[field])
        require(url.scheme in ('https','http') and url.hostname and
                url.username is None and url.password is None and not url.query and not url.fragment,
                'Source URL requires HTTP(S) without credentials, query or fragment')
    require(len(canonical(manifest).encode()) <= 8192, 'Source metadata exceeds its size limit')
    return manifest


def dependency_map(value):
    require(isinstance(value, dict) and len(value)<=100, 'Expected bounded pack dependencies')
    for name,version in value.items():
        identifier(name,'dependency pack ID')
        require(isinstance(version,str) and 0<len(version)<=80, 'Dependencies need explicit versions')
    return value


class Vault:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def _open(self, *, write=False):
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path,timeout=10)
        else:
            require(self.path.is_file(), 'Knowledge vault is missing; install a pack first')
            connection = sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True,timeout=10)
        with closing(connection) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            if write:
                db.executescript(SCHEMA)
            yield db

    def install(self, pack, version, sources, *, dependencies=None, expected=None):
        """Publish a snapshot only once every document and dependency validates."""
        identifier(pack,'pack ID')
        require(isinstance(version,str) and 0<len(version)<=80,'Pack version is required')
        dependencies=dependency_map({} if dependencies is None else dependencies)
        require(pack not in dependencies,'A pack cannot depend on itself')
        require(isinstance(sources,list) and 0<len(sources)<=250,'Expected 1 to 250 sources')
        entries={}
        total=0
        for item in sources:
            require(isinstance(item,dict),'Expected a source object')
            manifest=source_manifest(item.get('manifest'))
            ident=manifest['id']
            require(ident not in entries,f'Duplicate source: {ident}')
            payload=item.get('original')
            passages=item.get('passages')
            require(isinstance(payload,bytes) and 0<len(payload)<=MAX_DOCUMENT,'Invalid original document size')
            require(isinstance(passages,list) and 0<len(passages)<=1024,'Invalid passage collection')
            seen=set()
            for passage in passages:
                require(isinstance(passage,dict) and set(passage)=={'locator','heading','text'}
                        and all(isinstance(value,str) and value.strip() for value in passage.values()),
                        'Passages require a locator, heading and text')
                locator=passage['locator']
                require(len(locator)<=300 and len(passage['heading'])<=500 and len(passage['text'])<=30000
                        and locator not in seen,'Invalid or repeated passage locator')
                seen.add(locator)
            original_hash=fingerprint(payload)
            if 'sha256' in manifest:
                require(manifest['sha256']==original_hash,f'{ident}: source checksum mismatch')
            serialized=canonical(passages)
            total+=len(payload)+len(serialized.encode())
            require(total<=MAX_PACK,'Pack exceeds its size limit')
            entries[ident]=(manifest,original_hash,payload,serialized)
        manifest={'schema':'1.0','pack':pack,'version':version,'dependencies':dependencies,
                  'sources':[{**meta,'sha256':checksum,'passages_sha256':fingerprint(passages.encode())}
                             for meta,checksum,_,passages in (entries[key] for key in sorted(entries))]}
        snapshot=digest(manifest)
        require(expected is None or expected==snapshot,'Snapshot checksum mismatch')
        with self._open(write=True) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._assert_dependencies(db,pack,version,dependencies)
            if not db.execute('SELECT 1 FROM snapshots WHERE id=?',(snapshot,)).fetchone():
                db.execute('INSERT INTO snapshots VALUES (?,?)',(snapshot,canonical(manifest)))
                for ident,(_,checksum,payload,passages) in entries.items():
                    db.execute('INSERT OR IGNORE INTO blobs VALUES (?,?)',(checksum,payload))
                    db.execute('INSERT INTO sources VALUES (?,?,?,?)',(snapshot,ident,checksum,passages))
            self._index_passages(db,[part[3] for part in entries.values()])
            db.execute('INSERT INTO installed VALUES (?,?) ON CONFLICT(pack) DO UPDATE SET snapshot=excluded.snapshot',
                       (pack,snapshot))
        return snapshot

    def _index_passages(self, db, originals):
        try:
            db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS passage_index USING '
                       'fts5(checksum UNINDEXED, ordinal UNINDEXED, heading, body)')
        except sqlite3.OperationalError as error:
            if 'no such module' not in str(error):
                raise
            return
        db.execute('CREATE TABLE IF NOT EXISTS indexed_passages (checksum TEXT PRIMARY KEY)')
        for serialized in originals:
            checksum=fingerprint(serialized.encode())
            if db.execute('INSERT OR IGNORE INTO indexed_passages VALUES (?)',(checksum,)).rowcount:
                db.executemany('INSERT INTO passage_index VALUES (?,?,?,?)',[
                    (checksum,index,row['heading'],row['text'])
                    for index,row in enumerate(strict_json(serialized))
                ])

    def search_index(self, checksums, expression):
        if not checksums:
            return []
        with self._open() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='indexed_passages'").fetchone():
                return None
            serialized=canonical(sorted(checksums))
            stored=db.execute('SELECT COUNT(*) FROM indexed_passages WHERE checksum IN '
                              '(SELECT value FROM json_each(?))',(serialized,)).fetchone()[0]
            if stored!=len(checksums):
                return None
            try:
                return db.execute('SELECT checksum,ordinal FROM passage_index WHERE passage_index MATCH ? '
                                  'AND checksum IN (SELECT value FROM json_each(?))',
                                  (expression,serialized)).fetchall()
            except sqlite3.OperationalError as error:
                if 'no such module' not in str(error):
                    raise
                return None

    def _assert_dependencies(self, db, pack, version, requirements):
        installed={}
        for row in db.execute('SELECT manifest FROM installed JOIN snapshots ON snapshot=id'):
            stored=strict_json(row['manifest'])
            installed[stored['pack']]=(stored['version'],stored['dependencies'])
        installed[pack]=(version,requirements)
        for name,(_,dependencies) in installed.items():
            for other,required in dependencies.items():
                require(other in installed,f'{name}: missing pack {other}')
                require(installed[other][0]==required,f'{name} requires {other} {required}')
        try:
            TopologicalSorter({name:dependencies for name,(_,dependencies) in installed.items()}).prepare()
        except CycleError as error:
            raise ValueError('Circular pack dependencies') from error

    def snapshot(self, snapshot=None, *, pack='core'):
        with self._open() as db:
            if snapshot is None:
                row=db.execute('SELECT snapshot FROM installed WHERE pack=?',(pack,)).fetchone()
                require(row is not None,f'Pack {pack} is not installed')
                snapshot=row['snapshot']
            row=db.execute('SELECT manifest FROM snapshots WHERE id=?',(snapshot,)).fetchone()
            require(row is not None,'Unknown knowledge snapshot')
            manifest=strict_json(row['manifest'])
            require(digest(manifest)==snapshot,'Stored manifest checksum mismatch')
        return {'id':snapshot,**manifest}

    def read(self, source, snapshot=None, *, pack='core'):
        identifier(source,'source ID')
        pin=self.snapshot(snapshot,pack=pack)
        metadata=next((row for row in pin['sources'] if row['id']==source),None)
        require(metadata is not None,'Source is missing from this snapshot')
        with closing(self.documents(pin,[metadata])) as documents:
            return next(documents)

    def documents(self, pin, sources):
        with self._open() as db:
            for metadata in sources:
                row=db.execute('SELECT content, passages FROM sources JOIN blobs ON blob=hash '
                               'WHERE snapshot=? AND id=?',(pin['id'],metadata['id'])).fetchone()
                require(row is not None and fingerprint(row['content'])==metadata['sha256'] and
                        fingerprint(row['passages'].encode())==metadata['passages_sha256'],
                        'Stored source checksum mismatch')
                yield {'snapshot':pin['id'],'manifest':metadata,
                       'original':row['content'],'passages':strict_json(row['passages'])}

    def packs(self):
        if not self.path.is_file():
            return []
        with self._open() as db:
            rows=db.execute('SELECT pack,snapshot FROM installed ORDER BY pack').fetchall()
            return [{**self.snapshot(row['snapshot']),
                     'bytes':db.execute('SELECT COALESCE(SUM(length(content)),0) FROM sources '
                                        'JOIN blobs ON blob=hash WHERE snapshot=?',
                                        (row['snapshot'],)).fetchone()[0]} for row in rows]

    def activate(self, snapshot):
        pin=self.snapshot(snapshot)
        with self._open(write=True) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._assert_dependencies(db,pin['pack'],pin['version'],pin['dependencies'])
            db.execute('INSERT INTO installed VALUES (?,?) ON CONFLICT(pack) DO UPDATE SET snapshot=excluded.snapshot',
                       (pin['pack'],pin['id']))

    def uninstall(self, pack):
        """Remove the active pointer, retaining historical pins and original blobs."""
        identifier(pack,'pack ID')
        with self._open(write=True) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for row in db.execute('SELECT manifest FROM installed JOIN snapshots ON snapshot=id'):
                manifest=strict_json(row['manifest'])
                require(pack not in manifest['dependencies'],f"Pack {manifest['pack']} depends on {pack}")
            require(db.execute('DELETE FROM installed WHERE pack=?',(pack,)).rowcount==1,'Pack is not installed')

    def stats(self):
        with self._open() as db:
            count,total=db.execute('SELECT COUNT(*),COALESCE(SUM(length(content)),0) FROM blobs').fetchone()
            return {'unique_blobs':count,'unique_bytes':total,'database_bytes':self.path.stat().st_size}

    def embeddings(self, model, hashes):
        with self._open() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='embeddings' AND type='table'").fetchone():
                return {}
            return {row['text_hash']:strict_json(row['vector']) for row in db.execute(
                'SELECT text_hash,vector FROM embeddings WHERE model=? '
                'AND text_hash IN (SELECT value FROM json_each(?))',
                (digest(model),canonical(hashes)))}

    def store_embeddings(self, model, vectors):
        with self._open(write=True) as db, db:
            db.execute('BEGIN IMMEDIATE')
            require(db.execute('SELECT COUNT(*) FROM embeddings').fetchone()[0]+len(vectors)<=4096,
                    'Optional embedding cache is full')
            db.executemany('INSERT OR IGNORE INTO embeddings VALUES (?,?,?)',
                           [(digest(model),key,canonical(vector)) for key,vector in vectors.items()])

    def clear_embeddings(self):
        require(self.path.is_file(),'Knowledge vault is missing; install a pack first')
        with self._open(write=True) as db, db:
            return db.execute('DELETE FROM embeddings').rowcount
