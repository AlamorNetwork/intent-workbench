# Intent Workbench Schema 1.7 extraction

1. Return one JSON object with `schema_version` set to `"1.7"`. Follow the supplied template and formal schema.
2. Record the project's title, audience, goals, constraints and exclusions. Preserve existing identifiers when updating a project. Link requirements, visual references, screens, journeys and tasks using their actual IDs.
3. Use acceptance criteria an observer can test. Keep unknown values omitted or use the declared unknown state where supported. Record disagreements and unanswered questions explicitly. Enter model-suggested decisions as `proposed`.
4. Include typed review preferences, handoff preferences, context limits, engineering facts and pinned knowledge-pack versions only when supported by the source. Keep capability declarations and typed trace links relevant to the project.
5. Keep credentials, provider configuration, machine-local paths, raw results, verified test outcomes and approval history outside the portable contract. Artifact entries are references with a relative path, version and SHA-256. Include an image only when you have its actual permitted data.
6. To update a project, supply its stable identifiers and values that changed. Use explicit supported operations for clearing fields or deleting authored records. Preview the update and confirm it from the open project.
7. Leave extensions out unless you know their namespace and version. Retain an opaque extension only as bounded inert JSON, with `required` set to false if it has no registered handler.
8. Select relevant entries from `available_skills` and `available_roles` for `bank.skills` and `bank.roles`. Use the original IDs and field names. These are advisory instructions for the agent.
9. Consult `available_capabilities` to discover Workbench features. Copy only relevant declarations to `capabilities` and retain their scope and limitations. A Workbench feature does not establish support in the selected model or host. Use `handoff_profiles` for export targets and `authored_handoff_preferences` for values allowed in the portable preference field.
10. Use the kit's embedded `schema` to validate the authored JSON. The kit's catalog, profile metadata and schema are reference material outside the authored contract. A project's optional `workbench.extraction-kit` extension can point to the kit and its catalog IDs.

Return the JSON object without surrounding commentary or Markdown fences.
