# Design

## Context

The Python turn runner already builds a turn-local tool registry and resolves the agent's effective Skills. The core loop advertises those tools, loads Skill bodies on demand, and attributes tool results to the registry entry that executed the call. Agent records already persist editable settings used by existing sessions on the next turn. Managed startup configuration and bearer authentication have separate credential lifecycles.

## Goals / Non-Goals

- Reuse the existing invocation, Skill loading, and authorship paths. Keep HTTP traffic and credentials at the server boundary.
- Support local configuration from the UI and keep the HTTP contract node-agnostic.
- Defer MCP, generic HTTP tool definitions, multiple connections per built-in adapter, and credential import from the environment.

## Decisions

### Built-in catalog with one connection per adapter

The server owns a catalog keyed by stable integration ID. The Exa entry owns the default endpoint and tool definitions. Store only per-connection settings and the agent's ordered IDs. The API and UI derive display metadata and configuration status from the catalog and saved settings. A generic `kind` field would duplicate the adapter identity for the initial catalog. A later change can introduce an explicit adapter reference if multiple connections per adapter are needed.

### Resolve contributions once per turn

Persist agent selections separately from direct Skill attachments. In the normal turn runner, resolve direct Skills as today, obtain the selected integrations and their referenced managed Skills, then compose both inputs before invoking the core loop. Share the implementation with CLI paths that run a persisted agent with integration selections. Deduplicate Skill summaries by name, preserving effective direct Skills and then taking integration contributions in agent selection order. Resolve an integration Skill by its managed ID so a project namesake cannot replace that record. An attachment that was made independently follows its existing scope and precedence rules.

Compose tools from multiple sources using stable per-entry identity `(integration, integration ID, operation key)`. Detect name collisions when validating contributions rather than silently replacing tools. Keep the Exa adapter in `aodev-server` and exercise core composition using an in-memory provider. With the same inputs, client and native tool modes use the same captured registry. Tool mode `none` omits integration contributions before prompt assembly.

### Persist operator-entered credentials separately from startup configuration

Use an ordered SQLite migration for agent references and integration settings, with a managed Skill foreign key. Store authenticated ciphertext with the settings so key rotation, endpoint changes, and Skill edits can commit in one transaction. Keep the encryption key in a service-owned private file outside SQLite and the managed TOML. Bootstrap it locally with owner-only permissions on first credential write. Use a maintained authenticated-encryption implementation. If a credential exists and the local encryption key cannot be opened, report the connection as unavailable and preserve the saved state. The existing bearer token remains independent so rotating it does not invalidate integration credentials.

Use authenticated `GET /v1/integrations`, `GET /v1/integrations/{integration_id}`, and `PATCH /v1/integrations/{integration_id}`. The PATCH request accepts `endpoint`, nullable `skill_id` and nullable write-only `api_key`. Reads return a safe DTO with credential presence and local configuration status. Readiness reflects local configuration and does not probe the provider. Expose ordered `integration_ids` on the Agent create, patch, and read shapes. Keep all additions capability-gated, and generate WebUI contract types from OpenAPI.

Use HTTPS endpoints without embedded credentials, query strings, or fragments. Changing the endpoint origin clears its saved credential unless the operator supplies a key in the same update. Bind requests to the captured endpoint, and disable redirects for credential-bearing requests. WebUI changes to the key field are explicit, with omission preserving the key at the same origin. Follow the existing bearer flow and keep the raw value only in transient form state and the write request.

### Edit the managed Skill in Integrations

Replace the Skill picker with an optional Markdown body editor. On open, load the current body of the linked managed Skill. A first save with text creates and links a managed Skill with a unique name derived from the integration. For an existing link, update the same record's body and preserve its identity and other fields. Show the record in Skills using the normal editing flow. Changes from either page are visible wherever that Skill is used. Clearing the editor detaches the Skill and leaves the record in Skills.

Extend authenticated integration detail reads and patches with a nullable `skill_body` field. Omission on PATCH leaves the body unchanged and permits the existing link updates via `skill_id`. Null or a blank body detaches the Skill. Reject patches that supply both fields. Apply the existing managed Skill body validation. Save the Skill creation or edit, link change, and connection settings in a single transaction so a failed save leaves the previous state intact. The WebUI submits a body change only when the text changes.

### Exa tools and Skill serve different audiences

Use Exa's official `build-with-exa` Skill during implementation as developer reference. The supplied prompt installs a developer Skill and requests environment setup. Ship a separate sample that describes the tools aodev actually advertises. Document how to paste it into the Markdown editor in Exa settings. Its model-facing instructions can be as short as:

> Use `exa_search` to find relevant web sources and read the returned highlights. Use `exa_contents` to read pages when you already have their URLs or need more detail from a search result. Cite the source URLs for factual claims.

Use the existing async HTTP stack if it supports the needed limits. Send the configured key in Exa's authentication header and map provider responses to bounded, source-oriented tool results. For Contents, retain valid pages alongside sanitized per-URL failures. Confirm request and response shapes against the [Exa OpenAPI spec](https://exa.ai/docs/exa-spec.yaml) and use the [official developer Skill](https://github.com/exa-labs/agent-skills/tree/main/skills/build-with-exa) for endpoint and prompt guidance.

## Risks / Trade-offs

- Lost local encryption key → Mark affected connections unavailable and document restoration with the matching key, or clearing and re-entering the credentials. The service account that can read both files can decrypt the credentials.
- A large Exa response or a slow provider → Bound result counts, response bytes, and output text, and enforce request timeouts. Keep repeatable tests on a fake HTTP transport.
- A prior transcript may already contain material obtained from an integration → Preserve history. A new turn's available operations are governed by its current selection.

## Migration Plan

Apply the additive OpenAPI contract before route implementation and follow the existing SQLite migration and verified backup workflow. Existing agents start with no integrations. The catalog can display Exa as awaiting configuration on first open. For rollback, restore the pre-migration backup with matching earlier code. A backup of a post-migration database requires the matching private key file to recover saved credentials.
