# Proposal

## Why

Agents currently write to durable memory only when they decide to use a memory tool during a turn. Decisions, agreements, and unfinished work can be lost when the session stops or its context is reduced.

## What Changes

- Give the agent a short, memory-only pass when a server session becomes idle after a successful turn or a CLI session finishes normally. Run it before a future harness-managed context reduction can discard new activity. The current harness has no such reduction path.
- Respect the agent's selected memory tools and the existing rules for scope, provenance, and exact duplicates. Ask the agent to save only information worth carrying forward.
- Skip activity already offered to a save pass. Bound each pass and log its outcome without changing the ordinary turn or command result.
- Add a system default that starts disabled and a durable per-agent override. Configuration is available through TOML and the existing Agent API.
- Time-based and step-count triggers, harness-generated summaries, memory consolidation, additional deduplication, and settings UI are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `memory` covers the lifecycle triggers, the bounded memory-only pass, and its operational log.
- `agent-loop` clarifies the boundary between ordinary turns and the lifecycle save pass.
- `agents` covers the durable override and its optional Agent API contract.

## Impact

The Python server and CLI will call a shared core save path using the existing memory service. Session storage will track which committed activity has already been offered, and Agent storage will retain the override. The additive OpenAPI fields require regenerated models and capability-gated conformance tests.
