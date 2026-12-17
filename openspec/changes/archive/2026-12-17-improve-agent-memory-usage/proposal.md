# Proposal

## Why

Agents cannot browse earlier work without guessing search terms. Oversized entries can suppress recall, ASCII escapes waste space in multilingual notes, and the source cannot distinguish automatic saves from deliberate writes.

## What Changes

- **BREAKING** Combine search and read selections into `memory_read` for list, search and direct read. Migrate stored choices by logical OR. Keep three separate mutation permissions.
- Add compact paged `memory_list` results and improve tool descriptions and both memory guides.
- Enable event saves by default with explicit opt-outs. Preserve automatic digest eligibility and documentation access.
- Record creation method, turn, backend and model at write time. Leave unknown history null.
- Emit UTF-8 JSON, count encoded bytes and continue past oversized digest candidates.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `agents` — persist and migrate four memory permissions.
- `agent-roles` — inherit one read choice across layers.
- `agent-loop` — expand permissions into callable tools.
- `memory` — browse, preserve provenance, improve guidance, digest packing and save defaults.
- `http-api-contract` — version breaking settings writes and specify source fields.
- `webui` — synchronize existing controls and generated client only.

## Impact

OpenAPI, schemas, HTTP conformance, Python runtime, both SQLite stores, JSON serialization, documentation and client generation change. No new dependencies. Expect additional inference on eligible turns and broader reading for agents with only one former read permission. No panel, system prompt edits, visibility restrictions or semantic retrieval.
