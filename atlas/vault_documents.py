"""Normalize permitted originals without executing or fetching their contents."""

import io
from html.parser import HTMLParser
import re
from xml.etree import ElementTree

from .catalog import require, strict_json
from .vault import MAX_DOCUMENT, fingerprint, source_manifest


def _append(rows, locator, heading, body):
    body=body.strip()
    if not body:
        return
    for offset in range(0,len(body),30000):
        suffix=f':{offset}' if offset else ''
        rows.append({'locator':locator+suffix,'heading':heading[:500],
                     'text':body[offset:offset+30000]})


def _markdown(text, title):
    rows=[]
    heading=title
    locator='line:1'
    body=[]
    fence=None
    for line,content in enumerate(text.splitlines(),1):
        stripped=content.lstrip()
        marker=re.match(r'`{3,}|~{3,}',stripped)
        if marker:
            token=marker[0]
            if fence is None:
                fence=token
            elif token[0]==fence[0] and len(token)>=len(fence) and not stripped[marker.end():].strip():
                fence=None
        rest=content.lstrip('#')
        depth=len(content)-len(rest)
        is_header=not (marker or fence) and 1<=depth<=6 and rest[:1].isspace()
        header=rest.strip() if is_header else ''
        if header:
            _append(rows,locator,heading,'\n'.join(body))
            heading=header
            locator=f'line:{line}'
            body=[]
        else:
            body.append(content)
    require(fence is None,'Unclosed Markdown code fence')
    _append(rows,locator,heading,'\n'.join(body))
    return rows


class _HTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored=None
        self.parts=[]

    def handle_starttag(self, tag, attrs):
        if self.ignored:
            return
        if tag in ('script','style','template'):
            self.ignored=tag
        elif tag in ('h1','h2','h3','h4','h5','h6'):
            self.parts.append('\n'+('#'*int(tag[1]))+' ')
        elif tag=='pre':
            self.parts.append('\n```\n')
        elif tag in ('p','section','article','li','br'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if self.ignored:
            if tag==self.ignored:
                self.ignored=None
            return
        if tag=='pre':
            self.parts.append('\n```\n')
        elif tag in ('p','h1','h2','h3','h4','h5','h6','li'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)


def _structured(text, title, source_format):
    rows=[]
    if source_format=='xml':
        require(not re.search(r'<!\s*(?:DOCTYPE|ENTITY)',text,re.I),'XML DTDs and entities are unsupported')
        try:
            document=ElementTree.fromstring(text)
        except ElementTree.ParseError as error:
            raise ValueError('Malformed XML') from error
        for index,node in enumerate(document,1):
            _append(rows,f'element:{index}',node.tag.rsplit('}',1)[-1],
                    ''.join(node.itertext()))
        if not rows:
            _append(rows,'element:root',title,''.join(document.itertext()))
        return rows
    value=strict_json(text)
    if isinstance(value,dict) and isinstance(value.get('sections'),list):
        for index,section in enumerate(value['sections']):
            require(isinstance(section,dict) and isinstance(section.get('text'),str),
                    'Invalid structured document section')
            heading=section.get('heading',title)
            require(isinstance(heading,str) and heading.strip(),'Invalid section heading')
            _append(rows,f'/sections/{index}',heading,section['text'])
    else:
        require(source_format=='json','Indexed docset requires a sections array')
        _append(rows,'/',title,text)
    return rows


def normalize(manifest, original):
    manifest=source_manifest(manifest)
    require(isinstance(original,bytes) and 0<len(original)<=MAX_DOCUMENT,'Invalid original document size')
    require(manifest.get('sha256',fingerprint(original))==fingerprint(original),'Original document checksum mismatch')
    source_format=manifest['format']
    title=manifest['title']
    if source_format=='pdf':
        try:
            from pypdf import PdfReader
            from pypdf.errors import PdfReadError
        except ImportError as error:
            raise ValueError('PDF normalization needs the optional local pypdf package') from error
        rows=[]
        try:
            pdf=PdfReader(io.BytesIO(original),strict=True)
            require(not pdf.is_encrypted and len(pdf.pages)<=100,'PDF must be unencrypted and at most 100 pages')
            for index,page in enumerate(pdf.pages,1):
                _append(rows,f'page:{index}',title,page.extract_text() or '')
        except PdfReadError as error:
            raise ValueError('Malformed PDF document') from error
    else:
        text=original.decode('utf-8-sig')
        if source_format=='html':
            parser=_HTML()
            parser.feed(text)
            parser.close()
            rows=_markdown(''.join(parser.parts),title)
        elif source_format=='markdown':
            rows=_markdown(text,title)
        elif source_format in ('json','xml','docset'):
            rows=_structured(text,title,source_format)
        elif source_format=='text':
            rows=[]
            _append(rows,'line:1',title,text)
        else:
            raise ValueError('Unsupported local source format')
    require(0<len(rows)<=1024,'Document contains no searchable text or too many passages')
    if 'docset_path' in manifest:
        require(isinstance(manifest['docset_path'],str) and 0<len(manifest['docset_path'])<=200,
                'Invalid DocSet provenance path')
        for row in rows:
            row['locator']=manifest['docset_path']+'#'+row['locator']
    return {'manifest':manifest,'original':original,'passages':rows}
