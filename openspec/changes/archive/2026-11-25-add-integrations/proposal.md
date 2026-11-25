# Proposal

## Why

Agents need access to external APIs such as Exa Search. A single integration selection should provide the service's tools and any instructions for using them, while the operator configures the connection once.

## What Changes

- Add an Integrations catalog for server-provided adapters. Operators configure a connection's endpoint and API key and can write or edit its optional Markdown instructions on the same page. Those instructions are stored as a managed Skill and can also be edited in Skills. Agents select the integrations they can use.
- Resolve the tools and optional Skill from each selected, ready integration at the start of a turn and use the existing tool registry and Skill loader.
- Add an authenticated API and WebUI for integration management and agent selection. Operators can enter, replace, or clear the API key in the UI. The key is write-only.
- Ship Exa as the first adapter, with two tools backed by the Exa Search and Contents HTTP endpoints and a sample runtime Skill for using those tools.
- Keep MCP and user-defined HTTP adapters outside this change.

## Capabilities

### New Capabilities

- `integrations` covers the catalog, connection management, credential handling, and contributions of selected integrations to a turn.
- `exa-integration` covers the Exa adapter's Search and Contents tools and its runtime Skill example.

### Modified Capabilities

- `agents` adds durable integration selections and permits them to supply effective Skills.
- `skills` extends managed Skill reference integrity to integration settings and supports editing the same managed record from either page.

## Impact

The change affects the Python core, SQLite store, and server composition, the additive v1 HTTP contract and conformance suite, and the WebUI settings and agent editor. Exa is accessed from the server. The local conformance profile uses a deterministic adapter.

The server adds `cryptography` for authenticated encryption of operator-entered integration credentials.
