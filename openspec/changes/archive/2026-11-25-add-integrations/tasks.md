# Tasks

Start with the API contract and conformance cases (1.1–1.2), then implement the core and persistence (group 2). The API handlers (1.3) use that service. The Exa adapter (group 3) can be developed against the core interfaces while the UI (group 4) uses the generated API contract. Run the cross-layer check in 4.3 after all four groups are ready.

## 1. HTTP API and conformance

- [x] 1.1 Add the authenticated Integrations operations, capability flag, write-only PATCH key, and additive Agent integration IDs to OpenAPI and its shared schemas. Define omission, null, validation, and problem responses, then run `just api-lint` and regenerate server models.
- [x] 1.2 Add capability-gated HTTP conformance cases against a deterministic integration. Exercise authorization, configuration updates, key omission and clearing, safe reads, and Agent create and patch semantics without importing runtime code.
- [x] 1.3 Implement the routes and Agent field mapping against the integration service from group 2. Register the deterministic conformance adapter and verify the conformance cases and unchanged behavior for clients that omit the new field.

## 2. Core integration support and turn composition

- [x] 2.1 Add the core model for ordered agent selections and the composition rules for contributed tools and effective Skills. With fake sources, verify Skill precedence and deduplication, duplicate tool-name detection, and stable tool authorship.
- [x] 2.2 Add catalog settings, managed Skill references, and ordered Agent selections to the Python store. Add the SQLite migration, verified backup and rollback guidance, and tests for older databases, reopen, atomic updates, and deletion conflicts.
- [x] 2.3 Add local credential protection and the server-side integration service. Verify set, replace, preserve, clear, origin changes, failed patches, and missing encryption-key behavior. Check that API-shaped reads, logs, and startup configuration output contain no credential material.
- [x] 2.4 Compose selected ready integrations into the turn-local registry and existing Skill loader. Cover both tool-capable modes, tool mode `none`, unconfigured and detached integrations, and changes between turns in existing sessions. Exercise any CLI path that loads the same persisted agent.

## 3. Exa HTTP adapter

- [x] 3.1 Register Exa at its documented default endpoint. Implement bounded `exa_search` and `exa_contents` tools with the existing async HTTP client. Verify provider paths, request shapes, server-side authentication, response mapping, and redirect handling with a fake transport.
- [x] 3.2 Cover Exa's empty results, partial Contents failures, invalid arguments, timeouts, malformed responses, authentication failures, and rate limits. Verify that successful pages are retained and provider errors do not disclose the key or upstream body.
- [x] 3.3 Document the operator setup and provide the sample runtime Skill from the design using the actual tool names and arguments. Verify that creating and linking it exposes its instructions through `load_skill`. Use the supplied `build-with-exa` material as implementation reference.

## 4. WebUI management and agent selection

- [x] 4.1 Generate WebUI client types and add the capability-gated Integrations settings page. Cover endpoint and Skill edits, initial key entry, replacement and clearing, persistence on reload, and safe errors. Verify a previously saved key never fills the form.
- [x] 4.2 Add an Integrations multi-select to Agent create and edit. Verify saved selections and configuration statuses, including an already selected but unavailable integration and a server without the feature.
- [x] 4.3 Exercise the full flow with a fake Exa HTTP service and a tool-calling backend. Save a key and attach a managed Skill in the UI, select Exa for an agent, then verify tool use and Skill loading in an existing chat. Detach Exa and verify subsequent turns no longer get its contributions.

## 5. Inline integration instructions

- [x] 5.1 Extend the additive API contract with `skill_body` for integration detail and patch. Specify omission, clearing, validation, and compatibility with `skill_id` updates. Add HTTP conformance cases and regenerate server and WebUI types.
- [x] 5.2 Implement atomic creation, editing, and detachment of the linked managed Skill through integration settings. Test existing links, persistence across restart, shared edits, and rollback of invalid saves that also change connection settings.
- [x] 5.3 Replace the Integrations Skill picker with a Markdown editor that loads the current body and saves it with the connection settings. Test creating, reopening, editing on either page, and clearing the body while retaining the managed Skill in Skills.
- [x] 5.4 Update the Exa setup instructions to use the editor. Verify that an existing chat loads the saved sample on its next eligible turn and that subsequent edits and detachment affect later turns.
