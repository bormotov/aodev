# Design

## Context

The Python server already builds a tool registry per turn and resolves the Agent and Skill context before model execution. The HTTP System views expose an effective startup snapshot, backend catalog adapters, and integration settings. Those views serve operators and can contain installation-wide metadata. Workspaces are currently represented by configured roots and opaque workspace IDs. Projects carry their owning workspace in the store. See [the proposal](proposal.md) and [the system information requirements](specs/agent-system-information/spec.md).

## Goals / Non-Goals

**Goals**

- Use the existing turn and tool boundaries for scope, cancellation, tool authorship, and result handling.
- Keep entity and option descriptions aligned with shipped schemas and WebUI controls.

**Non-Goals**

- Additional operator endpoints, a new workspace catalog resource, or a second configuration source.
- New provider probes, background polling, or changes to the operator-facing memory statistics query.

## Decisions

### Persist the opt-in with the Agent

Add the optional v1 Agent field `system_information_enabled` to create, patch, and read schemas, and advertise `agent-system-information` through the existing Info capability collection when Agent management and the suite are wired. Use the Agent's existing configuration JSON and default a missing legacy value to false. Carry the field through the durable Agent and runtime config conversions and both stores. Use strict boolean validation at request and domain boundaries. The WebUI control follows the existing capability-gated Agent form and appears in the Agent's settings.

The regular Python HTTP server composes the suite after resolving the turn's durable Agent and scope using the existing tool registry. Agent management supplies the opt-in. Standalone CLI and the conformance server profile have no suite. Client and native tool invocation share one set of handlers.

### Bind inspection to the running session

Create a server-side read service that accepts an internally constructed scope and a fixed set of query types. Use the stored project to establish workspace ownership for project sessions, or the resolved default workspace for projectless sessions. Use the current Agent binding to narrow that scope. An unavailable workspace or a mismatch yields a global-only view, including for the memory context constructed for this suite. A stored project remains associated when its directory disappears, while disk Skill availability follows the existing fallback. An unresolved project never inherits a different workspace.

Reuse scope predicates and live Skill resolution, including qualified references, legacy aliases, and precedence. Agent and project listings cover the eligible workspace where applicable. Skill lookups use the active project and workspace context. Apply the same policy to nested references, scope labels, paths, and configuration arrays. Unknown or hidden IDs get one missing response. A list of workspaces contains at most the workspace eligible for that session and never enumerates other configured roots. Global integrations and backend or capability metadata use safe global projections. Integration readiness uses fixed status fields from the integration service. Provider endpoints and secret references are excluded from the model projection.

### Define a small, bounded tool surface

| Tool | Inputs and result |
| --- | --- |
| `system_describe` | Optional topic and cursor. Returns short schema-derived entity and setting descriptions with relationship and management locations. |
| `system_list` | Entity kind and cursor. Returns summaries for agents, Skills, workspaces, projects, integrations, capabilities, or backends. |
| `system_get` | Entity kind and visible ID or stable reference. Returns safe detail. For Agents and Skills it can explicitly request prompt or body text and continue an oversized value. |
| `system_list_models` | Backend ID and cursor. Reads the selected provider catalog using its existing adapter. Reports disabled, unsupported, or unavailable as fixed statuses. An empty catalog is a successful empty list. |
| `system_get_config` | Optional section and cursor. Returns effective, scoped setting rows and their edit locations. |
| `system_memory_stats` | No filters. Returns total and per-scope counts visible to this session. |

Expose strict argument schemas. For paginated lists start at 20 items and cap at 50. Cap all encoded responses at 8 KiB, including the wrapper and continuation. Apply ordering and scoping before taking a page, then account for the actual escaped payload size when selecting its boundary. Use bounded summaries for long display fields and an explicit detail continuation for long prompts and Skill bodies. Use opaque, authenticated continuations bound to the session scope, Agent, tool, query, and text version when applicable. Scope or query mismatch yields a fixed invalid-cursor outcome. Use stable keyset ordering for live catalogs and allow ordinary changes between pages. For model discovery, deduplicate and sort safe identifiers, preserve their exact form when returned, and read within a request deadline. A subsequent page can re-read the live catalog. Report freshness accordingly. Exclude raw provider diagnostics and perform no model loading or readiness checks.

### Derive descriptions and configuration from existing sources

Project descriptions, field names, types and requiredness from shipped OpenAPI schema sources and the existing managed option and backend definitions. Package any generated projection with the installed server. Keep a small explicit mapping for entity links and per-setting UI paths, backed by parity checks with real routes, tabs, and editor support. For instance, the Agent form controls backend and model, Projects controls project fields, and System's Backends tab exposes managed backend options. File or startup locations are labeled where there is no matching control.

Use effective startup data for running configuration and stable source labels such as default, managed, config file, environment, and CLI. Include editability under the running mode and restart semantics. Omit pending values, absolute source file paths, and raw startup data. For workspace-bearing options, keep only the eligible scope's safe projection. Reuse the existing model-catalog provider interface and extract shared lookup logic from the HTTP wrapper where appropriate. For memory, add a narrow aggregate read that shares the contextual eligibility predicate with recall, including matching Agent and authenticated user bindings, excludes deleted rows, and returns scoped counts from one read snapshot.

### Project safe fields before rendering model output

Declare an explicit allowlist per view and for safe configuration paths. Never serialize API DTOs, provider objects, or raw configuration maps directly into results. Credential values and references, unknown fields, credential-bearing or signed URLs, and raw error detail never enter the projection. Apply existing URL and recognized-secret redaction to permitted strings, including authored prompts, Skill bodies, and provider identifiers. Drop identifiers whose redaction would make an exact lookup misleading. Use the harness's escaped prompt-data encoder with fixed keys, a tool-specific delimiter, and an external trusted instruction. Sanitize before any text chunking, response construction, persistence, or event emission. Treat read failures as bounded status results and keep diagnostics behind the server's existing reporting boundary.

Use harness-owned tool author IDs to recognize previous inspection results. Preserve the call linkage with a fixed placeholder when assembling model history for a later or resumed turn. A fresh call reauthorizes access and reads current state. Keep this policy consistent for native callbacks and client results. The Apple Foundation Models backend treats supplied history as authoritative, so verify that its cached session cannot retain old tool content when the reconstructed history has a placeholder. This policy applies to direct tool payloads in model history. Existing transcript access and previously generated assistant replies follow the transcript contract.

## Risks / Trade-offs

- Schema additions can accidentally become model-visible. Keep schema-derived descriptions behind an explicit public projection and verify that unknown fields are excluded by default.
- UI controls and restart behavior can drift. Check the metadata against actual editability, supported sections, and capability gating.
- Read latency and payload size vary by provider and content. Bound catalog calls and responses and exercise deadlines, cursor validation, and text escaping with deterministic fixtures.
- Live reads can change between pages. Stable keyset ordering limits duplicate or missed items for unchanged records, and changed long text requires restarting its detail read.

## Migration Plan

Release the additive contract and generated models with the server and WebUI. Reuse the existing Agent configuration JSON, including for older records, so deployment requires no schema migration. The opt-in is false until saved. On rollback the previous server has no suite. If it rewrites an Agent's legacy config JSON during rollback, that Agent's opt-in might need to be enabled again after redeployment.
