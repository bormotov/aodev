# Proposal

## Why

Agents have memory tools, contextual recall, and lifecycle saves, but their existing instructions leave key decisions about when to search, what to retain, and how broadly to share it to the model. A short built-in Skill gives agents a common source of guidance that can be revised in Markdown.

## What Changes

- Ship an English `using-memory` Skill with a description that signals when to load it. Cover recall, durable notes, scope selection, duplicate reuse, secret redaction, the session digest, and the distinct purpose of lifecycle saves.
- Make the guide available on demand in ordinary turns with an available memory tool. Apply the same rule to new agents and existing agents that already select memory tools, with no saved attachment required.
- Supply the guidance to eligible lifecycle save passes through their existing instructions. Keep the pass's tool set and eligibility rules.
- Verify tool names against the runtime registry and provide a short set of manual or model-based checks.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agents` — Allow the memory guide to contribute to the effective Skill set without a saved attachment.
- `agent-loop` — Advertise the automatic guide alongside the existing on-demand Skills when a turn can use memory tools.
- `memory` — Define what the shipped guide covers and how the lifecycle save pass receives it.

## Impact

The Python server package gains a built-in Markdown asset. Regular CLI and server turn composition and the lifecycle save prompt use the new guidance. Existing API schemas, saved configuration, storage, and memory tool semantics need no changes.

## Out of Scope

Usage-data-derived rules, changes to memory tool or storage behavior, and a catalog of example entries.
