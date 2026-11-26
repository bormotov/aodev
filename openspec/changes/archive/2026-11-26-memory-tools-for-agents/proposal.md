# Proposal

## Why

Agents need to look up durable knowledge on demand and record decisions, preferences, and project knowledge for future sessions. The harness already provides scoped, persistent memory and automatic recall, but agents cannot explicitly query or change it.

## What Changes

- Add read-only search and read tools, plus tools to add, update, and soft-delete entries through the normal tool execution path.
- Derive all context and provenance from the running session. Search defaults to relevant memory and can explicitly widen to all memory. An add accepts a scope level and defaults to the session's stored project, with the existing system fallback for projectless sessions.
- Reuse harness rules for eligibility, exact duplicate detection on add, and escaped, delimited memory results. Explain durable memory use and exclusions in the tool descriptions.
- Let operators select the tools independently on each agent through the existing Agent API and editor, with an empty selection by default.

## Capabilities

### New Capabilities

### Modified Capabilities

- `memory` — Define the agent-facing operations, scope selection, visibility, and result presentation.
- `agent-loop` — Permit memory writes through explicitly enabled tool calls while preserving existing automatic recall.
- `agents` — Persist and expose each agent's tool selection.

## Impact

The change affects the shared Python memory harness, SQLite memory adapter, CLI and server turn composition, Agent OpenAPI schemas, generated clients and models, and the WebUI agent editor. Existing Memory HTTP operations keep their behavior.

## Non-goals

Automatic extraction of memory into context, event triggers, a detailed guidance Skill, and restoration of deleted entries are outside this change.
