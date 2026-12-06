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
| AI review and portable exports | Private intent or credentials leave the workspace unintentionally. | Workbench's separate AI workflow previews the selected data and requires consent. The in-memory key stays out of portable contracts. Atlas analysis and offline handoffs use the pinned local catalog. |
| Human approval | A suggestion, unsupported compliance statement, or claimed test result is treated as accepted. | Results start as proposals. Acceptance is explicit. Applicable mandatory controls require observed evidence and cannot be waived. |

This model covers the local deployment. Independently validate a hosted
deployment, third-party packages, and the exact tagged build before release.
