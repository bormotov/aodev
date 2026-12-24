# Proposal

## Why

A session owns the transcript. A summary belongs to the agent acting in it. Existing HTTP turns record outcomes without reliably tying each contribution to the participant, model and roles that produced it.

## What Changes

- Keep chat settings shared. Key compaction, usage, context size and prompt cache state by session and participant.
- Extend existing turn records across agent runs with the acting participant and effective model and roles. Keep one active turn per session, including resumable waits.
- Link new run messages and events to their turn. Expose optional message linkage in v1 and reuse event identifiers.
- Migrate existing context to the agent participant. Preserve recorded turns and leave unlinked history unlinked.

## Capabilities

### New Capabilities

- `turns` — durable execution identity, snapshots, attribution and termination across run paths.

### Modified Capabilities

- `session-participants` — ownership of context.
- `agent-loop` — participant-specific accounting and prompt cache isolation.
- `chat-commands` — participant-specific compaction checkpoints.
- `session-storage` — durable state, turn links and compatible upgrades.
- `http-api-server` — bind cancellation, failure and recovery to the admitted execution.
- `http-api-contract` — additive linkage in history and live output.
- `api-conformance` — verify correlation through HTTP.

## Impact

Python core, in-memory and SQLite stores, server, CLI, API schemas, conformance and generated client types change. Existing model requests, cache reuse, permissions and UI remain unchanged. No new dependencies, agent selection, multi-agent chats, parallel runs, usage displays or turn views.
