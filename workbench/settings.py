"""Filesystem roots and local server configuration."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'static'
HOST = os.getenv('IW_HOST', '127.0.0.1')
PORT = int(os.getenv('IW_PORT', '8787'))
MAX_BODY = 24 * 1024 * 1024
ALLOWED_MIME = {'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp','image/gif':'.gif'}
IMAGE_MIME = {suffix: mime for mime, suffix in ALLOWED_MIME.items()}

STATIC_FILES = {
    '/index.html': ('index.html', 'text/html; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/bank.js': ('bank.js', 'text/javascript; charset=utf-8'),
    '/redesign.js': ('redesign.js', 'text/javascript; charset=utf-8'),
    '/contract-tools.js': ('contract-tools.js', 'text/javascript; charset=utf-8'),
    '/atlas-workspace.js': ('atlas-workspace.js', 'text/javascript; charset=utf-8'),
    '/ai-settings.js': ('ai-settings.js', 'text/javascript; charset=utf-8'),
    '/folder-import.js': ('folder-import.js', 'text/javascript; charset=utf-8'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/redesign.css': ('redesign.css', 'text/css; charset=utf-8'),
}
