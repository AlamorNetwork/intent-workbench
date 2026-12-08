# Engineering Atlas on Intent Workbench

Atlas runs beside Workbench as an offline Python standard-library module. It
ingests Workbench Schema 1.0–1.7 and produces an advisory engineering sidecar.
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

## Offline knowledge vault

Use `vault coverage` to distinguish language profiles, source metadata and installed searchable sections. The selectable Go, Rust and TypeScript starters cover the pinned Go specification, a Rust ownership chapter and a TypeScript narrowing chapter. Their originals stay in the local vault under the acquisition and indexing policy for each source.

For a reproducible lexical evaluation, install `core`, `security`, `standards-openapi`, `language-python`, `language-go`, `language-rust` and `language-typescript`, then use the pinned dataset with the vault offline.

```bash
python -m atlas vault --db data/atlas-vault.sqlite3 evaluate docs/atlas/retrieval-evaluation.json
```

The report includes resolved citations, recall and precision at the selected search limit, reciprocal rank, context sizes, latency and measured Python memory. A case without applicable material reports missing coverage. Hybrid evaluation is available with explicit local-model arguments.

For local ZIP media, a vault install entry can provide `archive` with `path`, `member` and the archive `sha256` in addition to the member's own pinned `manifest.sha256`. Atlas reads the named member directly and validates both checksums before activation.

The vault is a separate SQLite file. The repository includes a synthetic guide
for trying the workflow without fetching any external content.

```powershell
python -m atlas vault install docs/atlas/example-vault.json
python -m atlas vault search "transaction rollback" --language en --domain storage
python -m atlas vault packs
python -m atlas vault freshness
python -m atlas vault export --out data/example-vault.pack.json
python -m atlas vault --db data/second-vault.sqlite3 import data/example-vault.pack.json
python -m atlas vault --db data/second-vault.sqlite3 search "transaction rollback"
python -m atlas vault benchmark "transaction rollback"
```

Save a returned citation as JSON and pass its file to `vault resolve`. To
activate an earlier pin, use `vault rollback SNAPSHOT_ID`. Removing an active
pack keeps its historical pins. The embedding cache can be cleared separately
with `vault clear-embeddings`.

Use `vault inventory` to see which references still require license and
acquisition review. To install permitted local documents, copy the example
manifest, set the exact source version and permissions, and add relative
paths. For approved official URLs without a local path, supply a pinned
`sha256` and explicitly pass `--online`. Optional PDF normalization uses
`pypdf`. The docset adapter accepts a structured JSON sections index or a
local unpacked Dash-compatible `.docset` directory. Put the directory path
in the manifest and set `format` to `docset`. Atlas reads the ordinary
`searchIndex` table and indexed HTML pages inside
`Contents/Resources/Documents`. It records the original HTML and a local
page and section locator for each match.
Store restricted material with `visibility: private`. Pack export requires
public visibility and permission to redistribute. Use `--signed` with
`ATLAS_PACK_VERIFY_KEY` set in a trusted environment to authenticate the
bundle with an operator-provided base64 key of at least 32 bytes. Exchange
the key separately from the bundle.

The starter catalog provides six individually selectable packs covering
SQLite transactions, SQLite input hardening, Python environments, FastAPI,
OpenAPI and the SQLite source guide. Install only the packs you need. The
starter listing gives each pack's pinned version, download size, dependencies
and portability. Python documentation is enabled for local use in this
catalog. Portable export of that pack is disabled.

```powershell
python -m atlas vault --db data/atlas-draft3.sqlite3 starters
python -m atlas vault --db data/atlas-draft3.sqlite3 starters --language python
python -m atlas vault --db data/atlas-draft3.sqlite3 install-starter core --online
python -m atlas vault --db data/atlas-draft3.sqlite3 search "transaction rollback"
```

The pinned sources and license URLs are recorded in
[`atlas/starter_packs.json`](../../atlas/starter_packs.json). After acquisition,
export a portable pack on the connected machine and use `vault import` on
the disconnected machine. Install dependencies before dependent packs.
Alternatively, place the reviewed originals in a local directory named by
their SHA-256 checksums and use `vault install-starter PACK --media DIRECTORY`.
Atlas checks each file against the starter manifest before accepting it.

Run `python -m atlas mcp --vault data/atlas-vault.sqlite3` to expose public
passage search, citation resolution, freshness and integrity checks through stdio.
Configure `IW_ATLAS_VAULT` on the Workbench server to add public evidence
through engineering preview and save. Both requests accept the same
`offline_query`, optional `offline_pack` and optional `offline_snapshot`.
The existing preview digest and save confirmation cover those citations,
which are preserved in `engineering/CONTRACT.json` in the project export.

For an optional local model, pass `--local-endpoint http://127.0.0.1:PORT`,
`--model`, `--model-version`, and `--model-license`. Vault search uses the
OpenAI-compatible `/v1/embeddings` route. Atlas `analyze` and `export`
accept `--vault` and `--vault-query` to include pinned evidence, and pass
public excerpts to `/v1/chat/completions` when the local model is selected.
The model's review is advisory and separate from the deterministic
engineering report. Set `ATLAS_AIR_GAPPED=1` to disable Atlas downloads and
external Workbench AI providers. Use OS network isolation when the whole
machine and its model service require an air-gap.

### Real-model acceptance on a laptop

Start a previously installed model server on a numeric loopback address.
With the required pack already installed, disconnect external networking,
set `ATLAS_AIR_GAPPED=1`, then replace the four model arguments with the
local runtime values:

```powershell
$env:ATLAS_AIR_GAPPED = '1'
python -m atlas export docs/atlas/example-intent.json --profile docs/atlas/example-profile.json --vault data/atlas-draft3.sqlite3 --vault-query "transaction rollback" --local-endpoint http://127.0.0.1:11434 --model MODEL --model-version VERSION --model-license LICENSE |
  Out-File -Encoding utf8 data/atlas-local-acceptance.json
python -m atlas validate data/atlas-local-acceptance.json
```

Check that `local_review.status` is `advisory` and that each reported
citation resolves against the pinned vault. Record the model and corpus
versions and the OS network observations with the result. A reported
`unavailable` is an explicit degraded outcome.

Run the same check with `--local-tools` if the server supports OpenAI-style
function calling. The model may request one already selected public passage
by index. The default mode provides excerpts directly in its context.

## Workbench integration

Open a project and select **Atlas tools** in its tab bar. You can also reach the same panel from the workspace sidebar or the home shortcut. The panel searches the catalog, previews a JSON profile, saves a proposal on confirmation, and downloads the engineering report.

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
