# Contract history, AI review, and acceptance evidence

## Import and migration

Import accepts Schema 1.0 through 1.7. Use the extraction kit template for new
files. Open Import JSON to preview field errors, links, and image availability
before creating a new draft. The project you already have open is separate
from the imported draft. The [Schema 1.6 template](../template_v0.9.json) uses
the historical filename `template_v0.9.json`. Read the `schema_version` field
to identify the contract format. The running app serves the same template
at `/api/template`. Atlas sidecars use a separate format.

To update an existing project, open its overview and select **Update this
project with JSON**. Reuse the saved IDs when updating existing items and use
new IDs for new entries. For example, an update that links two existing
requirements can contain:

```json
{
  "schema_version": "1.6",
  "requirements": [{"id": "REQ-001", "dependencies": ["REQ-002"]}]
}
```

In the preview, `/schema_version` identifies an unsupported contract version,
`/project/title` identifies a missing title for a new import, and
`/requirements/0/dependencies` identifies an invalid dependency in the first
requirement. Existing IDs and protected fields are preserved by the update.
After a legacy 1.x import, exporting portable JSON writes Schema 1.6.

Preflight reports both locations when recognized explicit clauses disagree
about backend, theme, connectivity, or data persistence. Write one clause
per line. Numeric ranges such as `latency >= 200 ms` and
`latency <= 100 ms` produce a warning when the metric and unit match.
The warning leaves approval to the reviewer.

History keeps up to 30 named snapshots and 20 MiB of snapshot documents per
project. Snapshots point to local image assets. Restore saves the prior
state, then creates a new draft version. The private History backup ZIP
contains project storage and any available referenced images. Keep it private
and extract it into a separate standardized project directory when recovering
a backup. Ordinary schema JSON and handoff ZIPs are the portable formats.

## Import an existing project folder

Choose **Import from project folder** in the sidebar and select the project
root using the browser folder chooser. Review the files read and confirm to
create a new draft.

If the folder contains `PROJECT_CONTEXT.json`, Workbench validates and imports
the portable contract first. A single `PROJECT_CONTEXT.1.7.json` or
`*_Intent_1.7.json` also works. If multiple alternatives exist, choose the
intended file in the JSON dialog. For an export with a reference map, it also
imports mapped local PNG, JPG, GIF and WebP images within the attachment
budget. Missing or oversized assets appear in the preview.

For other folders, Workbench reads a product summary or opening paragraph from
recognized project briefs and README files. It imports explicit Markdown rows
from `REQUIREMENTS.md` or `docs/REQUIREMENTS.md` with an ID and requirement
column, preserving the ID and source line. A named acceptance column or a
criterion with the same ID in `ACCEPTANCE_TESTS.md` supplies acceptance
criteria. Missing or conflicting content is shown in preview for review.

The importer reads up to 256,000 bytes each from the selected requirements and
acceptance documents, and up to 6,000 bytes of each recognized Markdown document for notes. It lists
recognized configuration filenames and common folders in technical context.
Source code, environment files, dependency contents, and Git metadata stay
outside the import. The resulting Schema 1.7 project is a draft.

After import, open **Update this project with JSON** to merge a follow-up
contract into that draft. Select **Install in project folder** to export the
updated contract into the same folder when ready. Browser write permission
is requested at that step.

## Update an existing contract with JSON

Open the saved project and choose **Update this project with JSON** from the project overview. The sidebar **Import JSON** action always creates a new project.
A Schema 1.0–1.6 file can contain a complete contract or only the sections to
add or update. Use stable IDs and review the preview before confirming.

Items with new IDs are added. For existing IDs, supplied nonempty fields
update the draft and relationship lists are combined. Omitted items, stored
test evidence, and protected requirement content are preserved. The prior
contract and the imported draft both appear in History. Confirming a stale
preview after another save is rejected.

To update a previously installed folder, use **Install in project folder**
and select the same folder. The browser asks for write access. Files that
will be replaced are copied to `.intent-workbench-backups/update-v<version>-<time>/`.
Other files in the folder remain in place.

## Delete or restore a project

From the open project's overview, select **Delete project** and confirm. The
project is removed from the active list and appears under **Project Trash**
in the sidebar. Use **Restore** there to return the same project to the active
list. The contract, uploaded images, history, and files already installed in
an external project folder are retained.

## Optional AI review

Open **AI connection settings** from the sidebar, even before choosing a
project. Provide the OpenAI-compatible Chat Completions base URL, model ID
and API key. The key is optional for an explicitly addressed loopback
provider. The workspace connection is reused by project reviews until
the server restarts or the temporary connection is cleared.

The connection test sends a synthetic message and no project data. As an
alternative to the in-memory UI settings, configure `IW_AI_MODEL`,
`IW_AI_API_KEY` and optionally `IW_AI_BASE_URL` in the server environment.
The Workbench listener stays on loopback. Outbound providers require HTTPS
or an explicit loopback HTTP port. Redirects are disabled.

Save the project and choose which sections and images to include. You may
add a review focus, evidence counts by requirement, and a summary of the
current Atlas decisions. Evidence counts omit raw logs, artifacts and
source notes. Atlas context requires a current, non-stale report. None of
these optional items is sent until selected and confirmed.

Preview shows the exact outgoing JSON, with only image bytes omitted. Each
selected image is represented by its MIME type, size and SHA-256 digest.
Up to three attached images of 2 MiB each and 512 KiB of text are allowed.
URL-only images stay unverified. Consent applies to the previewed data,
provider and credentials. A change to them requires a fresh preview.

Ratings and draft suggestions are advisory. Review weights are set per
request, and N/A dimensions are excluded from the weighted score. Reports
and decisions are stored locally. The provider key stays in server memory
and is not part of project files, exports or preview responses.

## Acceptance evidence format

Import a UTF-8 JSON array, an object with an evidence array, or a UTF-8 CSV.
Use at least one requirement_id or journey_id, a timezone-aware timestamp,
a source or tester, and a description or artifact identifier. Optional values
include task_id and type. Status values are pass, fail, blocked, not_run, and
unverified. Include the observed result in description to count pass or fail
as a reported result. An artifact-only pass or fail appears as unverified.

Example for the included contract, with a deliberately unexecuted test:

```json
[
  {
    "requirement_id": "REQ-007",
    "journey_id": "UAT-001",
    "status": "not_run",
    "timestamp": "2026-11-25T12:00:00Z",
    "source": "Example QA plan",
    "type": "browser",
    "description": "Execution pending"
  }
]
```

```csv
requirement_id,journey_id,status,timestamp,source,type,description
REQ-007,UAT-001,not_run,2026-11-25T12:00:00Z,Example QA plan,browser,Execution pending
```

Artifact references are inert text. Shared handoff archives, portable schema
exports and AI requests exclude evidence. Evidence reports are exported
explicitly from the Evidence page as JSON, CSV, or Markdown.

## Task context and revision review

In Handoff, select a target and a task, then generate a task preview. The preview lists mandatory records with their inclusion reason and deferred IDs that can be retrieved from the same project revision. A stale digest or a budget overflow blocks download. Token counts are UTF-8 byte estimates unless an exact local tokenizer is supplied to the compiler. ZIP downloads carry file hashes and a pinned target profile.

History includes structural changes, advisory classifications, impact links and invariant findings. A classification describes a detected pattern and requires review. Review also shows explicit applicability questions for missing engineering facts.

Evidence JSON may include `artifact_metadata` containing `test_id`, `revision`, `producer`, `scope`, `method`, `sha256` and `content_base64`. The importer checks the content digest and discards the raw bytes after the check. It displays the producer's result as a reported result. A matching digest verifies artifact integrity.

With `method` set to `workbench-result-v1`, the decoded UTF-8 JSON must also match the metadata's test ID, revision, producer and scope and the evidence row's status and sorted requirement IDs. Local Atlas parsers produce observations for the submitted artifact. Imported tool reports carry their own provenance and execution claims.
