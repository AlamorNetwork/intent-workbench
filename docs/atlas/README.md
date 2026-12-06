# Engineering Atlas on Intent Workbench

Atlas runs beside Workbench as an offline Python standard-library module. It
ingests Workbench Schema 1.0–1.6 and produces an advisory engineering sidecar.
It uses a pinned, inspectable knowledge snapshot and never executes
imported source, commands, or documents.

The separately exported Atlas Draft 2 and the original Workbench contract
reuse requirement identifiers. This implementation maps Atlas work by its
task names and the original Draft 2 source. Existing Workbench requirements
are referenced by their original IDs. The merged contract is left intact.

## Quick start

From the repository root:

```powershell
python -m atlas validate-catalog
python -m atlas search SQLite --kind storage
python -m atlas neighbors control-access
python -m atlas export docs/atlas/example-intent.json --profile docs/atlas/example-profile.json
```

Keep CLI input files under the current working directory. Paths and symbolic
links are resolved before reading. The bundled snapshot is available from
any working directory when Atlas is on Python's module search path.

Redirect export output to save a sidecar. With Windows PowerShell 5.1, use
`Out-File -Encoding utf8` when saving JSON. Markdown is available with
`--format markdown`. JSON snapshots can also be consumed by YAML 1.2
readers. JSON remains dependency-free. For YAML documents with native YAML
syntax, install optional `PyYAML` in the CLI environment and use a
`.yaml` or `.yml` extension. Quote dates and schema version numbers.
Atlas accepts JSON-compatible values and rejects duplicate mapping keys,
anchors, aliases, and explicit tags.

The profile specifies explicit project classes, facts, hard constraints,
capabilities, decision-to-requirement links, and scoring weights. A missing
fact yields an unknown or a question. Incompatible candidates are rejected
before scoring. Seed scores cover simplicity judgments, and unsupported
dimensions remain visible in the output. Record accepted decisions
explicitly with the `decide` command and a reason.

## Workbench integration

From the Workbench home page, open **Atlas tools** and select a project. The UI searches the catalog, previews a JSON profile, saves a proposal on confirmation, and downloads the engineering report.

Use the existing local server. Under `/api/projects/<id>/engineering`:

- `GET` returns the current engineering draft, staleness and revision metadata.
- `POST /preview` takes `{"profile": {...}}` and returns the sidecar and digest.
- `POST /save` takes the same profile, digest and `"confirm": true`.
- `POST /review` takes the saved digest, decision ID, state, reason and explicit confirmation.
- `POST /validate` takes in-memory artifact descriptors, evidence and optional policy exceptions.

A saved, current sidecar travels in Workbench exports as
`engineering/CONTRACT.json` and an accepted-decision handoff as
`engineering/HANDOFF.json`. A change to the underlying intent makes the
sidecar stale. It is excluded from the active handoff until regenerated.
The normal portable contract and its approval status remain independent.

The loopback catalog search is `GET /api/atlas/v1/catalog?q=...`.
For MCP stdio clients, use `python -m atlas mcp` with the repository as
the working directory. Tools accept data in their arguments. They cannot open
caller-supplied paths or run commands.

## Validation and catalog contribution

- Use `python -m atlas validate <sidecar>` with `--artifacts` and
  `--evidence` to check declared evidence, Python and INI syntax, JSON
  including optional required keys, and CSV table shape. These checks do
  not execute artifacts or establish functional correctness.
- A pass or fail needs an observed description, source and timezone-aware
  timestamp. Applicable mandatory controls cannot be waived. Artifacts and
  evidence may link only to requirement IDs present in the sidecar.
- Stage proposed knowledge in a separate versioned JSON file, then run
  `python -m atlas review-catalog-update <candidate>`. The command reports
  additions, removals and modifications. Pin an explicitly reviewed snapshot
  with `--catalog <path>` and retain the previous file for rollback.
- Use `python -m atlas stage-pypi pytest 8.3.4` to review metadata for a
  pinned release of a supported package. This explicit CLI command fetches only
  from PyPI, rejects redirects, and stages release provenance with a SHA-256
  fingerprint. To store the candidate in a separate file, redirect
  `stage-pypi pytest 8.3.4 --format catalog` to a new path. Keep the prior
  snapshot for rollback and pin the candidate only after review.
- `python -m atlas compatibility pytest cpython` reports a catalogued
  runtime association. With optional `packaging` installed, use
  `python -m atlas compatibility django cpython --release 5.2.1 --python-version 3.9`
  to check the pinned PyPI Python declaration. A declared match does not establish
  wheel availability, support on a particular operating system, or successful execution.
- `python -m atlas propose-facts <text-file>` proposes facts from a limited
  set of explicit English and Persian statements. It also reads explicit
  constraints such as `storage deployment must be embedded` and lists budget
  bounds as requiring cost evidence. Review the unresolved lines and conflicts
  before entering facts and constraints into a profile.
- `python -m atlas benchmark docs/atlas/example-intent.json --profile docs/atlas/example-profile.json`
  measures a local analysis workload. `compare-benchmarks` compares reports
  only when their catalog, workload, repetition count, units and environment match.
- Source metadata records authority, public URL, revision or version,
  verification date, retrieval and license state. Store original summaries
  and links. Keep unknown licenses explicit and avoid including copied
  source text. The structural schemas live in `atlas/knowledge.schema.json`
  and `atlas/engineering.schema.json` and runtime checks validate IDs and links.

## Scope of the initial implementation

The expanded snapshot contains 197 records, including 30 language profiles,
52 runtime-linked framework and tool profiles, and 20 storage options.
All 30 language profiles link to a reviewed primary reference. Source review
records whether it covered a public standards entry, an official specification,
or project documentation. Released versions and platform compatibility require
separate evidence. Eight pinned Python package releases include PyPI metadata.
Workbench and ordinary Atlas analysis can run offline against a pinned
catalog. The explicit PyPI staging command is the network-enabled path.
Supported artifact checks are static and consume the supplied evidence.

### Trust boundaries

Workbench and MCP accept untrusted structured data and bounded artifact
descriptors. They operate on the pinned catalog without fetching user
URLs or running imported source. The local CLI reads files explicitly
selected by its caller. The optional PyPI adapter accepts a catalogued
package and release and connects to the fixed PyPI host. Review a proposed
snapshot before pinning it. Treat source claims, supplied test observations,
and compliance decisions as evidence with stated scope.
See the [threat model](SECURITY.md) for the controls checked at each boundary.
