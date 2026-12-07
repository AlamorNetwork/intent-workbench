"""Loopback HTTP server, request guards, and response encoding."""

import html
import json
import os
import re
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from atlas.catalog import strict_json

from . import storage
from .common import safe_header_value, utc
from .routes import dispatch
from .settings import HOST, MAX_BODY, PORT


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt,*args): print(f'[{utc()}] {self.address_string()} {fmt%args}')
    def send(self,status,obj,*,headers=None):
        # JSON is a distinct response path; payload characters remain intact after decoding.
        body=html.escape(json.dumps(obj,ensure_ascii=False),quote=False)
        payload=body.replace('&lt;',r'\u003c').replace('&gt;',r'\u003e').replace('&amp;',r'\u0026').encode('utf-8')
        self.send_headers(status,'application/json',len(payload),headers)
        self.wfile.write(payload)

    def send_bytes(self,body,content_type,headers=None):
        self.send_headers(200,content_type,len(body),headers)
        self.wfile.write(body)

    def send_file(self,file,content_type):
        with file.open('rb') as source:
            self.send_headers(200,content_type,os.fstat(source.fileno()).st_size)
            shutil.copyfileobj(source,self.wfile)

    def send_headers(self,status,content_type,length,headers=None):
        content_type = safe_header_value(content_type)
        content_type = content_type.replace('\r', '').replace('\n', '')
        extra_headers = []
        for k,v in (headers or {}).items():
            if not isinstance(k,str) or not re.fullmatch(r'[A-Za-z0-9-]+',k,flags=re.ASCII):
                raise ValueError('Invalid response header name')
            v = safe_header_value(v)
            extra_headers.append((k,v.replace('\r', '').replace('\n', '')))
        self.send_response(status);self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(length));self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        if not content_type.startswith('text/html'):
            self.send_header('Content-Security-Policy',"sandbox; default-src 'none'")
        for k,v in extra_headers:self.send_header(k,v)
        self.end_headers()
    def body(self):
        n=int(self.headers.get('Content-Length','0'))
        if n<0 or n>MAX_BODY:raise ValueError('Request must be between 0 and 24 MiB')
        return self.rfile.read(n)
    def json_body(self):return strict_json(self.body().decode('utf-8-sig'))
    def require_local_host(self):
        if HOST in ('127.0.0.1','localhost','::1'):
            value = self.headers.get('Host','')
            if value and not re.fullmatch(r'(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?',value,re.I):
                raise ValueError('Use the local Workbench address')

    def require_local_origin(self):
        self.require_local_host()
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).netloc != self.headers.get('Host'):
            raise ValueError('Cross-origin write requests are not accepted')

    def do_GET(self):
        try:
            self.require_local_host()
            dispatch(self, 'GET', urlparse(self.path).path)
        except (FileNotFoundError, ValueError) as error:
            self.send(404, {'error': str(error)})
        except Exception as error:
            self.send(500, {'error': str(error)})

    def do_POST(self):
        try:
            self.require_local_origin()
            dispatch(self, 'POST', urlparse(self.path).path)
        except (ValueError, KeyError) as error:
            self.send(400, {'error': str(error)})
        except FileNotFoundError as error:
            self.send(404, {'error': str(error)})
        except Exception as error:
            self.send(502, {'error': str(error)})

    def do_PUT(self):
        with storage.MUTATIONS:
            try:
                self.require_local_origin()
                dispatch(self, 'PUT', urlparse(self.path).path)
            except (ValueError, KeyError) as error:
                self.send(400, {'error': str(error)})
            except FileNotFoundError as error:
                self.send(404, {'error': str(error)})
            except Exception as error:
                self.send(500, {'error': str(error)})


def serve():
    if HOST not in ('127.0.0.1', 'localhost'):
        raise SystemExit('Intent Workbench requires a loopback address.')
    print(f'Intent Workbench ready: http://{HOST}:{PORT}')
    print(f'Local data folder: {storage.DATA}')
    # S5332: this local UI binds to IPv4 loopback and never listens on a network interface.
    listener = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    listener.serve_forever()  # NOSONAR — S5332: loopback-only local UI
