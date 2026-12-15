"""Validate and persist images supplied in portable contracts."""

import base64
import binascii
import uuid

from .settings import ALLOWED_MIME
from .storage import upload_file

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_EMBEDDED_BYTES = 16 * 1024 * 1024
MAX_BASE64_LENGTH = ((MAX_IMAGE_BYTES + 2) // 3) * 4


def matches_image_container(raw, mime):
    """Check container structure without decompressing untrusted pixels."""
    if mime == 'image/png':
        return (len(raw) >= 45 and raw.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR')
                and any(raw[16:20]) and any(raw[20:24])
                and raw.endswith(b'\x00\x00\x00\x00IEND\xaeB`\x82'))
    if mime == 'image/jpeg':
        return (len(raw) >= 16 and raw.startswith(b'\xff\xd8\xff')
                and b'\xff\xda' in raw and raw.endswith(b'\xff\xd9'))
    if mime == 'image/webp':
        return (len(raw) >= 20 and raw.startswith(b'RIFF') and raw[8:12] == b'WEBP'
                and raw[12:16] in (b'VP8 ', b'VP8L', b'VP8X')
                and int.from_bytes(raw[4:8], 'little') == len(raw) - 8)
    if mime == 'image/gif':
        return (len(raw) >= 15 and raw[:6] in (b'GIF87a', b'GIF89a')
                and any(raw[6:8]) and any(raw[8:10]) and raw.endswith(b';'))
    return False


def valid_image_bytes(raw, mime):
    # Existing AI review also accepts images from legacy direct uploads.
    return bool(raw) and len(raw) <= MAX_IMAGE_BYTES and (
        (mime == 'image/png' and raw.startswith(b'\x89PNG\r\n\x1a\n')) or
        (mime == 'image/jpeg' and raw.startswith(b'\xff\xd8\xff')) or
        (mime == 'image/webp' and raw.startswith(b'RIFF') and raw[8:12] == b'WEBP') or
        (mime == 'image/gif' and raw[:6] in (b'GIF87a', b'GIF89a')))


def decode_embedded_image(data):
    if not isinstance(data, str):
        raise ValueError('image_data must be a Base64 data URL')
    head, separator, encoded = data.partition(',')
    if not separator or not head.startswith('data:') or not head.endswith(';base64'):
        raise ValueError('image_data must be a Base64 data URL')
    mime = head[5:-7]
    if mime not in ALLOWED_MIME:
        raise ValueError('embedded image format must be PNG, JPEG, WebP or GIF')
    if len(encoded) > MAX_BASE64_LENGTH:
        raise ValueError('embedded image exceeds 8 MiB')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('invalid Base64 in image_data') from None
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError('embedded image exceeds 8 MiB')
    if not raw:
        raise ValueError('embedded image is empty')
    if not matches_image_container(raw, mime):
        raise ValueError('image bytes do not match the declared format')
    return mime, raw


def inspect_embedded_images(entries, *, keep_bytes=False):
    """Report each supplied image, retaining bounded decoded bytes only for writes."""
    results, staged = {}, []
    total = 0
    for index, record in enumerate(entries):
        if not isinstance(record, dict) or 'image_data' not in record:
            continue
        try:
            mime, raw = decode_embedded_image(record['image_data'])
            if total + len(raw) > MAX_EMBEDDED_BYTES:
                raise ValueError('embedded images exceed the combined 16 MiB limit')
        except ValueError as error:
            results[index] = {'status': 'invalid', 'error': str(error)}
            continue
        total += len(raw)
        results[index] = {'status': 'valid', 'bytes': len(raw)}
        if keep_bytes:
            staged.append((index, mime, raw))
    return results, total, staged


def restore_embedded_images(project, payload, *, preview=False, written=None):
    results, _, staged = inspect_embedded_images(payload.get('references', []), keep_bytes=not preview)
    for index, image in results.items():
        if image['status'] == 'invalid':
            identifier = project['references'][index]['id']
            raise ValueError(f"Reference {identifier}: {image['error']}")
        if preview:
            project['references'][index]['availability'] = 'attached'
    for index, mime, raw in staged:
        name = uuid.uuid4().hex + ALLOWED_MIME[mime]
        asset = upload_file(project['id'], name)
        asset.parent.mkdir(parents=True, exist_ok=True)
        with asset.open('xb') as target:
            if written is not None:
                written.append(asset)
            target.write(raw)
        project['references'][index].update(filename=name, availability='attached')
    return project
