# Proposal

## Why

Ideas, Review and Debate publish immutable documents to the same table through three separate write paths. The current shape requires every result to have a launch and a chat, which makes a future human-authored task summary depend on a fictitious scenario.

## What Changes

- Define a shared, immutable board result record owned by a project and card. Keep authorship, short summary and structured content distinct from optional run provenance.
- Route all three scenario publishers through the same persistence and lookup boundary. Keep each scenario's validation, completion logic and document builder.
- Migrate existing session databases without rewriting published documents, historical input snapshots or public identifiers.
- Preserve v1 list and detail representations, launch history, attachment eligibility, ordering, access checks, lifecycle and event behavior.
- Leave human result entry, summary generation, repeat Take and Run, reopening, automatic context assembly and user-facing history to the separate task-result-history change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `session-storage` — common card-owned result persistence, optional provenance, preservation across upgrades and atomic scenario publication.

## Impact

Python core result types, the SQLite session store and its ordered migration, scenario producers, storage and integration tests, and recovery documentation. The existing scenario contract remains the compatibility baseline. No HTTP, WebUI, agent tool, Rust or memory database changes. No new dependency. Existing implementations without scenario persistence gain no additional capability.
