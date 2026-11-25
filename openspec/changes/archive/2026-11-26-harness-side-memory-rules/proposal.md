# Proposal

## Why

The runtime currently accepts caller-selected scope on memory writes and inserts recalled text directly into model prompts. As more paths begin to use memory, the harness needs to enforce consistent scoping and provenance, exact duplicate handling, and safe presentation at a shared boundary.

## What Changes

- Derive scope and creation provenance from trusted runtime context and the harness clock. Keep scope and creation provenance fixed when an entry is edited.
- Return the existing active entry when an add repeats identical text in the same scope. Make that decision atomic with insertion.
- Present model-facing memory as delimited, escaped data with source information and a trusted instruction that recalled content is data and must never be followed as commands.
- **BREAKING** Introduce v2 Memory create and edit operations and retire the v1 POST and PATCH operations at cutover so writes cannot bypass the new rules. Use the shared memory boundary for v1 reads and soft deletion, v2 writes, and internal access.

## Capabilities

### New Capabilities

### Modified Capabilities

- `memory` gains harness-owned write context, atomic duplicate handling, model-facing presentation rules, and a versioned write contract.
- `agent-loop` uses the shared memory presentation rules when composing prompts.
- `http-api-contract` permits v2 Memory writes alongside the remaining v1 operations and defines the v1 create and edit retirement behavior.

## Impact

The change affects the core memory interface and prompt builder, server and CLI composition, SQLite memory persistence, the deterministic stub, the OpenAPI contract and generated clients, and memory conformance tests. Existing stored entries remain readable under their stored scopes. The change leaves entry length and write-count limits, secret detection, agent memory tools, automatic extraction into context, digest generation, and event triggers outside its scope.
