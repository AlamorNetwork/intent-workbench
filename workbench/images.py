"""Validation and storage of images embedded in portable contracts."""

import base64
import uuid

from .settings import ALLOWED_MIME
from .storage import upload_file

def valid_image_bytes(raw, mime):
    return bool(raw) and len(raw)<=8*1024*1024 and (
        (mime=='image/png' and raw.startswith(b'\x89PNG\r\n\x1a\n')) or
        (mime=='image/jpeg' and raw.startswith(b'\xff\xd8\xff')) or
        (mime=='image/webp' and raw.startswith(b'RIFF') and raw[8:12]==b'WEBP') or
        (mime=='image/gif' and raw[:6] in (b'GIF87a',b'GIF89a')))


def restore_embedded_images(p,payload, *, preview=False, written=None):
    """Explicit image_data is opt-in: ordinary URL-only JSON never downloads assets."""
    entries=payload.get('references',[])
    total=0
    for i,original in enumerate(entries):
        data=original.get('image_data') if isinstance(original,dict) else None
        if not data:continue
        if not isinstance(data,str) or not data.startswith('data:') or ';base64,' not in data:
            raise ValueError(f'Reference {i+1}: invalid image_data data URL')
        head,encoded=data.split(',',1)
        mime=head[5:].split(';')[0]
        if mime not in ALLOWED_MIME:raise ValueError(f'Reference {i+1}: unsupported embedded image')
        if len(encoded)>11_200_000:raise ValueError('Embedded image exceeds 8 MB')
        try:raw=base64.b64decode(encoded,validate=True)
        except (ValueError,base64.binascii.Error):raise ValueError('Invalid base64 image_data')
        if not valid_image_bytes(raw,mime):raise ValueError('Embedded image has invalid signature or size')
        total+=len(raw)
        if total>16*1024*1024:raise ValueError('Images in JSON exceed 16 MB; use regular image uploads')
        if preview:
            p['references'][i]['availability']='attached'
            continue
        name=uuid.uuid4().hex+ALLOWED_MIME[mime]
        asset=upload_file(p['id'],name)
        asset.parent.mkdir(parents=True,exist_ok=True)
        with asset.open('xb') as target:
            if written is not None:
                written.append(asset)
            target.write(raw)
        p['references'][i]['filename']=name
        p['references'][i]['availability']='attached'
    return p
