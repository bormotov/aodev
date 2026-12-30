# Proposal

## Why

A result can lead to several new tasks, but today their source and execution order live in chat. Users and agents need to follow that history and trust that every start respects unfinished prerequisites, including concurrent launches.

## What Changes

- Connect cards on one board through provenance, symmetric relatedness and directed dependencies. Preserve a reason and optional precise result provenance, including tasks created before the source worker finishes.
- Reject dependency cycles with the complete path. Enforce prerequisites atomically on every fresh start while preserving existing workers, finish and retry semantics.
- Expand agent tools and packaged board Skills. Require a one-use inline review for adding a prerequisite to an existing card and for every removal. Give users navigation and review in this iteration.
- In both board views show expandable links and result-specific outputs. Place unblocked cards first in each column and link every unresolved blocker beside a lock.
- Supply references to related work on start. Keep a card's own historical context intact.
- Defer cross-board links, manual link editors, scheduling, graph visualization, Run skill selection, artifact references and OpenSpec orchestration. Future aodev-opsx-* wrappers can use these primitives independently of upstream OpenSpec Skills.

## Capabilities

### New Capabilities

- `task-relations` — relation semantics, provenance, dependency enforcement, agent operations, review, public reads and presentation.

### Modified Capabilities

- `project-kanban-board` — condition fresh starts on satisfied dependencies and include direct references in the existing start context.

## Impact

Additive capability negotiation, HTTP response and approval schemas, conformance fixtures, Python domain, both session stores and migration, runtime and board Skills, generated clients, shared WebUI and documentation. No new dependency, new workflow column, upstream Skill modification or Rust implementation.
