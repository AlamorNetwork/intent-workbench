# Portable project contracts

## Schema 1.6 coverage inventory

The table maps the project editor, the normalization boundary and the portable
JSON or ZIP. Paths use JSON Pointer syntax with `*` for a collection item.
The portable constructor is `workbench/contracts.py`. The per-record limits and
enum defaults are implemented in `workbench/models.py`; skill, role and document
limits are in `workbench/bank.py`.

| Tab or surface | Source path and fields | Type and boundary | Portable destination and privacy |
|---|---|---|---|
| Project Brief | `/project/title`, `summary`, `audience`, `goals`, `non_goals`, `technical`, `constraints` | Text. Goals, exclusions and constraints also accept input string lists. Title is capped at 150 characters and other fields at 30,000 in 1.6. | Authored project JSON and contract ZIP. |
| Requirements | `/requirements/*/{id,title,text,category,policy,source,source_note,acceptance,priority,dependencies,phase,reference_ids}` | Up to 500 records. Text, enumerations and bounded requirement/reference ID lists. | Authored JSON and requirement documents. Unknown values may normalize to defaults in 1.6. |
| References | `/references/*/{id,name,mode,url,notes,preserve,modify,forbidden,related_requirements,availability,image_status,image_data}` | Up to 100 records. Text, role and ID links. `image_status` is derived. Embedded JPEG/PNG/WebP/GIF bytes are explicitly optional and individually limited to 8 MiB. | Authored reference metadata, optional image data in JSON, and local attachments in ZIP. Storage filenames are local. |
| Screen Design | `/screens/*/{id,name,purpose,layout,components,interactions,states,responsive,tokens,acceptance,role,related_requirements}` | Up to 200 visual specifications. Text, role and links. | Authored JSON and visual intent document. |
| User Journeys | `/journeys/*/{id,name,preconditions,steps,expected,actual,status,related_requirements}` | Up to 200 scenarios. Text, status enum and requirement links. | Authored scenario and legacy reported results. Acceptance Evidence is a separate store. |
| Task Board | `/tasks/*/{id,title,description,phase,status,priority,owner,depends_on,requirement_ids,acceptance,evidence,notes}` | Up to 500 tasks. Text, enums and linked IDs. Completed tasks require evidence text. | Authored tasks, legacy reported status/evidence, and generated plan/board in ZIP. |
| Skill and Role Bank | `/bank/skills/*/{id,name,category,description,source,content}`, `/bank/roles/*/{id,name,category,description,source}`, `/bank/documents/*` | Up to 60 skills and 200 roles. Document keys use the fixed allowlist in `bank.py`. | Authored advisory data, managed Markdown and selected instruction files. |
| Project Knowledge | `/design_system`, `/architecture`, `/workflow`, `/conflicts`, `/notes` | Text. Legacy imports stringify structured values and cap them at 80,000 characters. | Authored JSON and context documents. |
| Review and Traceability | Audit, links and approval state | Computed by `workbench/audit.py`; approval is local project state. | Generated ZIP summaries. New imports are drafts. |
| Contract History | Snapshot records, previous state and asset pointers | `workbench/history.py`; 30 snapshots with a 20 MiB combined bound. | Local state, explicit backup ZIP. |
| Handoff Profiles | Profile selection and file manifest | Codex, Claude Code or generic. The selected profile is a request option in 1.6. | Generated ZIP entrypoint and manifest. |
| AI Review | Provider, selection, weights, previews and responses | Session or environment settings and local derived reports. | Provider URL, model, credentials and raw reports stay outside the portable contract. |
| Atlas Tools | User profile, proposals, persisted sidecar and pinned corpus | `workbench/routes/engineering.py` and `atlas/`. | Separate reviewed engineering files in ZIP. Vault and private documents stay local. |
| Acceptance Evidence | Imported test records and versions, plus report filters | `workbench/evidence.py`; metadata is tracked as reported evidence. | Local batches and explicit report export. |

Schema 1.6 historically ignores unknown keys and normalizes some invalid
values. Explicit compatibility export preserves its historic representation.
Limit checks belong at the point of entry for newer contracts.

## Schema 1.7

Start with the [blank template](../template_v1.7.json), the
[complete synthetic example](schema-1.7-example.json) and the
[AI extraction instructions](../AI_EXTRACTION_PROMPT_1.7.md).
The [formal schema](../workbench/portable-1.7.schema.json) lists every required
field, type, enum and structural bound. The legacy template remains at
[`template_v0.9.json`](../template_v0.9.json).

| Authored field | Contents |
|---|---|
| `decisions` | Stable ID, title, rationale and requirement links. Imported decisions are proposed. |
| `review_policy` | Focus, redactions, rating weights and optional context preferences. The provider and consent remain in the AI Review workflow. |
| `handoff_preferences` | Preferred Codex, Claude Code or generic profile and desired reference inclusion. |
| `context_policy` | Character budget and exclusions for handoff context. |
| `engineering_profile` | Atlas classes, facts, constraint rows, capability bindings, weights and exact requested knowledge pack versions. |
| `artifacts` | ID, kind, version, SHA-256, safe relative locator and optional authored snapshot checksum. |
| `capabilities` and `questions` | Declared capability state and unresolved questions with optional requirement links. |
| `trace_links` | Typed origin and destination IDs with a typed relationship. |
| `extensions` | Dotted namespace, version, required flag and up to 32 KiB of inert JSON per payload. Registry entry `workbench.annotations` accepts version `1`. Unknown optional entries are retained and shown in preview. An unsupported required entry is rejected. |
| `operations` | Update-only commands. Clear a supported project text field such as `/project/summary` or delete an identified decision, question, capability, trace link or artifact. Omitting a field leaves saved values in place. |

Use **Import JSON → Download template 1.7** for a new project. To update a
project, open it and choose **Update this project with JSON**. The preview
reports errors using JSON pointers, such as `/requirements/0/title` for an
oversized title or `/trace_links/0/to_id` for a missing ID. Confirmation
binds the current payload and, for an update, the current project version.

In **Review**, open **Portable Schema 1.7 settings** to edit the authored
blocks. The explicit 1.7 export also converts an eligible legacy project to
the new portable format. An existing 1.7 project can request an explicit
1.6 compatibility export after confirming its list of omitted fields.
Historical inputs from 1.0 through 1.6 remain readable.

The managed bank documents are `BASE_DOCUMENTATION.md`,
`IMPLEMENTATION_NOTES.md`, `DESIGN_GUIDELINES.md`, `SECURITY_NOTES.md` and
`AGENT_HANDOFF.md`. Optional `image_data` is a PNG, JPEG, WebP or GIF data
URL with an 8 MiB decoded limit per image. Keep an existing URL or ID when
you lack the original image bytes.

Extract delivery ZIP files before importing. Either select the intended JSON
directly or open the extracted folder. The folder importer recognizes a root
`PROJECT_CONTEXT.json`, `PROJECT_CONTEXT.1.7.json`, `*_Intent.json`, and
`*_Intent_1.7.json`. It prefers `PROJECT_CONTEXT.json` and asks you to choose
when other candidates compete. A folder without a recognized contract can
produce a draft from known documents, with a different preview message.

The preview reports reference actions, links, valid and invalid embedded
images, missing attachments, and the decoded bytes needed for new images.
A URL-only reference remains a reference and its image is not fetched. A
declared attachment without bytes is shown as missing. Invalid embedded
images prevent confirmation, with a reason identified by reference ID.
Browser file and text import accept up to 10,000,000 bytes. HTTP request
bodies are limited to 24 MiB. Embedded images are limited to 8 MiB each and
16 MiB combined after decoding. The existing packaged-folder budget for
separate files listed in `references/REFERENCE_MAP.md` is 6 MiB.
The downloadable 1.7.2 Extraction Kit includes these delivery and import
instructions in its `instructions` field.

For HTTP integrations, use `GET /api/template?schema_version=1.7` or
`GET /api/extraction-kit?schema_version=1.7`. The latter returns the versioned
kit with the embedded formal schema, skill and role catalogs, scoped Workbench
capability declarations, a complete example and supported handoff export targets.
`GET /api/schema/1.7` and `GET /api/example/1.7` serve the standalone downloads.
The bundled catalog offers 63 roles and 31 skills for selection. The per-project
limits are 200 roles and 60 skills. The
`authored_handoff_preferences` list gives the values accepted by Schema 1.7.
Host and model capabilities are recorded as unknown in the profile metadata.
The optional `workbench.extraction-kit` extension in the [Engineering Atlas
project JSON](extraction/PROJECT_CONTEXT.json) is an inert locator with catalog IDs. Project skill instructions and
feature declarations are portable in `bank.skills` and `capabilities`.

Send a new contract to
`POST /api/import/preview`, then send `contract`, `digest` and
`confirm: true` to `POST /api/import`. Preview responses expose
`reference_import`. Successful new and update responses return `import_result`
with committed record and image counts alongside the project. These reports
are HTTP response fields. The portable contract stays at Schema 1.7.
For an existing 1.7 project,
`GET /api/projects/ID/json?schema_version=1.6&preview=1` returns the
compatibility loss list and digest.

Supply a previously declared sidecar's JSON through
`POST /api/projects/ID/portable-artifacts/preview` and then confirm it with
`/portable-artifacts/apply`. Workbench checks the supplied bytes against the
canonical JSON SHA-256 and records the attachment as unverified. Inspect its
status with `GET /api/projects/ID/portable-artifacts`. Local attached reports
stay outside the portable JSON. A current Atlas report can be included in the
ZIP with `include_engineering=1`. Use the separate History backup for snapshots.
