# Atlas threat model

Atlas makes advisory engineering decisions from user-supplied contracts and a
pinned knowledge catalog. Its assets include private intent and artifacts,
the integrity of provenance and decisions, and the availability of the local
Workbench process.

| Boundary | Risk | Guard and verification |
|---|---|---|
| Workbench HTTP and MCP | Untrusted clients supply paths, imported directives, or large records. | HTTP uses loopback and local-origin validation. MCP accepts bounded structured arguments and rejects path arguments. Fixtures exercise input limits, data-only processing, and path guards. |
| Artifact validation | A supplied program or configuration attempts to become executable. | Validators parse only supported formats. They do not invoke interpreters or shell commands. Unsupported formats are reported as unknown. YAML input rejects explicit tags and aliases. |
| Knowledge imports | A source claims authority, includes restricted content, or contradicts another claim. | Catalog sources contain metadata. Opposing claims retain independent references. Proposals require review before a snapshot is pinned. |
| Optional PyPI staging | A registry response redirects, is oversized, or supplies mismatched metadata. | A fixed HTTPS destination, response check, size cap and pinned package identity constrain the adapter. It emits a candidate without editing the baseline or installing packages. |
| Offline vault and portable bundles | An import tampers with the original, changes normalized passages, or contains restricted documents. | Vault pins address manifests by SHA-256 and verify original and normalized bytes. Portable exports require public visibility and explicit redistribution rights. A shared operator key can authenticate a bundle. Bundle contents are structured JSON and do not supply extraction paths. |
| Native DocSet | A supplied index refers outside its documentation tree or uses a virtual or generated path table. | The importer limits the SQLite index, opens it read-only, accepts a stored path from the ordinary index table, and resolves documented HTML files inside the selected DocSet. |
| Optional Atlas local model | Document instructions try to cause execution or a connection outside the host. | The adapter accepts only an explicit numeric loopback address, sends bounded public context and handles replies as advisory data. Server-side AI redirects and external providers are blocked in air-gapped mode. OS-level isolation must cover the model process separately. |
| AI review and portable exports | Private intent or credentials leave the workspace unintentionally. | Workbench's separate AI workflow previews the selected data and requires consent. The in-memory key stays out of portable contracts. Atlas analysis and offline handoffs use the pinned local catalog. |
| Human approval | A suggestion, unsupported compliance statement, or claimed test result is treated as accepted. | Results start as proposals. Acceptance is explicit. Applicable mandatory controls require observed evidence and cannot be waived. |

This model covers the local deployment. Independently validate a hosted
deployment, third-party packages, and the exact tagged build before release.
