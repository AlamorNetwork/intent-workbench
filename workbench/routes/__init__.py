"""Match local API paths and delegate to their feature handlers."""

import re

from . import ai, contracts, engineering, evidence, projects, workspace


_ROUTES = {
    'GET': tuple((re.compile(path), handler) for path, handler in (
        workspace.GET + engineering.GET + projects.GET + contracts.GET + evidence.GET + ai.GET
    )),
    'POST': tuple((re.compile(path), handler) for path, handler in (
        ai.POST + engineering.POST + projects.POST + evidence.POST + contracts.POST + workspace.POST
    )),
    'PUT': tuple((re.compile(path), handler) for path, handler in projects.PUT),
}


def dispatch(request, method, path):
    for pattern, handler in _ROUTES[method]:
        match = pattern.fullmatch(path)
        if match:
            return handler(request, match)
    if method == 'GET':
        return workspace.serve_static(request, path)
    return request.send(404, {'error': 'Not found'})
