"""Shared time, Markdown formatting, and header validation."""

from datetime import datetime, timezone

def utc(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def escape_md(s): return str(s or '').replace('\\','\\\\').replace('|','\\|')

def safe_header_value(value):
    """Block HTTP response splitting through any caller-provided header."""
    if not isinstance(value, str) or any(c in value for c in '\r\n\x00'):
        raise ValueError('Invalid response header value')
    return value
