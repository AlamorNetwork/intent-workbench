"""Storage and freshness of engineering sidecars."""

from atlas.catalog import digest as atlas_digest

from .contracts import portable_contract

def atlas_current(project):
    report=project.get('_atlas')
    if not report:
        return None
    return {'contract':report,'digest':atlas_digest(report),
            'stale':report['intent']['hash']!=atlas_digest(portable_contract(project))}


def store_atlas_contract(project, report):
    old=project.get('_atlas')
    if old and old!=report:
        project['_atlas_revisions']=(project.get('_atlas_revisions',[])+[old])[-5:]
    project['_atlas']=report
