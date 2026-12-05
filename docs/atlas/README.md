# Engineering Atlas on Intent Workbench

Atlas runs beside Workbench as an offline Python standard-library module. It
ingests Workbench Schema 1.0–1.6 and produces an advisory engineering sidecar.
It uses a pinned, inspectable knowledge snapshot and never executes
imported source, commands, or documents.

## Quick start

From the repository root:

```powershell
python -m atlas validate-catalog
python -m atlas search SQLite --kind storage
python -m atlas neighbors control-access
python -m atlas export docs/atlas/example-intent.json --profile docs/atlas/example-profile.json
```

Redirect export output to save a sidecar. With Windows PowerShell 5.1, use
`Out-File -Encoding utf8` when saving JSON. Markdown is available with
`--format markdown`. JSON snapshots can also be consumed by YAML 1.2
readers. Atlas currently parses the JSON subset, including a JSON document
saved with a YAML extension.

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
  `--evidence` to check declared evidence and Python or JSON syntax. A
  syntax pass does not establish functional correctness.
- A pass or fail needs an observed description, source and timezone-aware
  timestamp. Applicable mandatory controls cannot be waived. Artifacts and
  evidence may link only to requirement IDs present in the sidecar.
- Stage proposed knowledge in a separate versioned JSON file, then run
  `python -m atlas review-catalog-update <candidate>`. The command reports
  additions, removals and modifications. Pin an explicitly reviewed snapshot
  with `--catalog <path>` and retain the previous file for rollback.
- Source metadata records authority, public URL, revision or version,
  verification date, retrieval and license state. Store original summaries
  and links. Keep unknown licenses explicit and avoid including copied
  source text. The structural schemas live in `atlas/knowledge.schema.json`
  and `atlas/engineering.schema.json` and runtime checks validate IDs and links.

## Scope of the initial implementation

The starter snapshot contains 61 records, 15 source entries and 18 typed
links. It includes five language profiles, one runtime, one compiler tool and
four storage options. The broader catalog targets in Draft 2, comprehensive
benchmark data and policy certification are future work. Catalog update
review runs on supplied local snapshots. There is no automatic remote
source collection. Artifact validation currently checks Python and JSON
syntax and consumes supplied evidence. It does not run language-specific
test suites or external builds.
