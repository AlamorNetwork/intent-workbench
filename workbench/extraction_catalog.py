"""Workbench feature descriptions for the portable extraction kit."""

KIT_VERSION = '1.7.2'

# Availability describes the implementation within the scope of each description.
# It is independent of requirement completion and of host or model capability.
_FEATURES = (
    ('CAP-074', 'Handoff profile registry with revisioned file conventions and explicit unknowns for host and model capabilities.'),
    ('CAP-075', 'Profile-specific handoff ZIP, manifest preview and task-scoped context download.'),
    ('CAP-076', 'Task context budgeting with UTF-8 byte estimates, reserved headroom and blocking when mandatory context exceeds the budget.'),
    ('CAP-077', 'Progressive context loading with pinned deferred records fetched against the current packet digest.'),
    ('CAP-078', 'Task dependency and requirement closure with missing-link and cycle checks.'),
    ('CAP-079', 'Baseline, compiled and progressive context benchmarking with size estimates and mandatory record retention checks. Real-model token use, caching and task quality remain unverified.'),
    ('CAP-080', 'Context integrity validation checks the current contract and packet hashes and mandatory records.'),
    ('CAP-081', 'Structural history diff with advisory change classifications and source paths.'),
    ('CAP-082', 'Intent drift review compares current evidence with contract scope and distinguishes suspected drift and unverified items.'),
    ('CAP-083', 'Requirement impact review traces affected records through explicit links and flags stale inputs.'),
    ('CAP-084', 'Contract completeness review uses project applicability and flags blocking missing facts.'),
    ('CAP-085', 'Contract regression checks compare revisions for protected changes, broken dependencies and stale evidence.'),
    ('CAP-086', 'Typed evidence import checks artifact digests, revision scope, staleness and conflicts. Reported execution retains its claimed provenance.'),
    ('CAP-087', 'Atlas coverage reports identify locally searchable documentation and metadata-only language profiles. Searchable content depends on installed packs.'),
    ('CAP-088', 'Version-pinned Atlas packs support license and integrity checks, staged updates, offline transfer and rollback.'),
    ('CAP-089', 'Atlas imports inert Ruff, ESLint and Clippy reports for language-aware validation and records unsupported inputs as unknown.'),
    ('CAP-090', 'Offline lexical retrieval evaluation checks citations against pinned documentation. Real-model semantic, hybrid and engineering evaluation remain unverified.'),
    ('IW-PORTABLE-CONTRACT', 'Schema 1.7 JSON preview, confirmed import and update, portable export and explicit Schema 1.6 compatibility export.'),
    ('IW-FOLDER-IMPORT', 'Import an existing portable project or extract a draft summary and explicitly documented requirement rows from selected local files. Missing fields are reported for review.'),
    ('IW-ATLAS-OFFLINE', 'Local Atlas catalog, engineering proposals, policy checks and pinned documentation search. An installed vault is needed for document retrieval.'),
    ('IW-ATLAS-MCP', 'Atlas offers optional read-only MCP queries when its server is configured in the host.'),
)


def capability_rows():
    return [{'id': ident, 'state': 'available', 'description': description}
            for ident, description in _FEATURES]
