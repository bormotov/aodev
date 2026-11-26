# Proposal

## Why

The harness currently recalls memory by searching for terms in the latest user message. Relevant facts can be missed when the message uses different words or when the agent never calls a memory tool.

## What Changes

- Add a memory digest to the shared prompt assembly path. It contains active system memory and entries bound to the session's workspace, project, agent, or user, ordered by most recent update.
- Replace automatic search by user message with this digest. Explicit searches through the memory tools and API remain available.
- Compute and render the digest once when a turn begins, including a new turn in an existing session. Reuse it throughout generation and tool calls.
- Use the shared escaped memory block with scope and available source information. Apply a small configurable size limit, with zero disabling the digest.
- Keep smarter ranking, search-driven retrieval, new event triggers, and a settings UI outside this change.

## Capabilities

### New Capabilities

### Modified Capabilities

- **`agent-loop`** defines when the digest is computed and how the loop uses it in prompts.
- **`memory`** defines which entries appear and how recency and the size limit determine the result.
- **`system-configuration`** defines the digest budget as a managed startup setting.

## Impact

The Python harness and its CLI and server wiring use the existing scoped memory list, shared renderer, and prompt builder. The managed configuration contract gains one additive option. The existing `memory.recalled` event keeps its metadata-only v1 shape. The change uses the existing memory database schema.
