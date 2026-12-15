"""Local project files, upload paths, and mutation lock."""

import json
import os
import re
from pathlib import Path
from threading import RLock

from .common import utc
from .settings import ROOT

DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True)
MUTATIONS = RLock()

def safe_child(base, name, pattern):
    """Resolve an allowlisted single path component inside a trusted root.

    Normalize the whole path *before* validating its final containment. Doing
    so prevents traversal and symlink escapes, and makes the security boundary
    visible to static analyzers rather than relying only on regex filtering.
    """
    if not isinstance(name, str) or re.fullmatch(pattern, name, flags=re.ASCII) is None:
        raise ValueError('Invalid file path component')
    root = os.path.realpath(os.fspath(base))
    candidate = os.path.realpath(os.path.join(root, name))
    # Check a whole directory component, including on Windows case-insensitive paths.
    prefix = os.path.normcase(root).rstrip(os.sep) + os.sep
    if not os.path.normcase(candidate).startswith(prefix) or os.path.normcase(os.path.dirname(candidate)) != os.path.normcase(root):
        raise ValueError('Path escapes authorized directory')
    return Path(candidate)


def project_dir(pid):
    return safe_child(DATA, pid, r'[a-f0-9]{32}')


def upload_file(pid, filename):
    project = project_dir(pid)
    uploads = project / 'uploads'
    if uploads.resolve().parent != project:
        raise ValueError('Upload folder escapes project directory')
    return safe_child(uploads, filename, r'[a-f0-9]{32}\.(?:png|jpg|webp|gif)')


def existing_upload(pid, filename):
    # Older projects may contain a legacy or invalid image name; treat it as
    # unavailable rather than attempting to access an untrusted path.
    if not filename:
        return None
    try:
        return upload_file(pid, filename)
    except ValueError:
        return None

def read_stored_project(folder, *, include_deleted=False):
    file = safe_child(project_dir(folder.name), 'project.json', r'project\.json')
    if not file.is_file():
        raise FileNotFoundError('Project not found')
    project = json.loads(file.read_text('utf-8'))
    if not isinstance(project, dict) or project.get('id') != folder.name:
        raise ValueError('Stored project ID does not match its directory')
    if project.get('_deleted_at') and not include_deleted:
        raise FileNotFoundError('Project not found')
    return project


def stored_project_folder(pid):
    if not isinstance(pid, str) or not re.fullmatch(r'[a-f0-9]{32}', pid, flags=re.ASCII):
        raise ValueError('Invalid project ID')
    # Match the requested ID against filesystem entries before opening a project.
    # A captured HTTP path segment never becomes a filesystem path.
    for folder in DATA.iterdir():
        if folder.name == pid:
            return folder
    raise FileNotFoundError('Project not found')


def read_project(pid):
    return read_stored_project(stored_project_folder(pid))


def public_project(project):
    return {key:value for key,value in project.items() if not key.startswith('_')}


def save_project(p, folder=None):
    p['updated_at']=utc()
    d=project_dir(p['id']) if folder is None else project_dir(folder.name)
    d.mkdir(parents=True,exist_ok=True)
    tmp=safe_child(d, 'project.tmp', r'project\.tmp')
    opened=False
    try:
        with tmp.open('w',encoding='utf-8') as target:
            opened=True
            json.dump(p,target,ensure_ascii=False,indent=2)
        tmp.replace(safe_child(d, 'project.json', r'project\.json'))
    except (OSError,ValueError,TypeError):
        if opened:
            tmp.unlink(missing_ok=True)
        raise


def list_projects(*, deleted=False):
    projects=[]
    for folder in DATA.iterdir():
        try:
            project=read_stored_project(folder,include_deleted=deleted)
            if bool(project.get('_deleted_at')) != deleted:
                continue
            item={key:project.get(key) for key in ('id','title','summary','status','updated_at','version')}
            if deleted:
                item['deleted_at']=project['_deleted_at']
            projects.append(item)
        except (ValueError,OSError):
            continue
    sort_key='deleted_at' if deleted else 'updated_at'
    return sorted(projects,key=lambda project:project.get(sort_key) or '',reverse=True)
