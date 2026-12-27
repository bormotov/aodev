# Proposal

## Why

A score can hide an objection that would change a decision. Debate lets the user see what would settle each objection, how the author responded and what remains disputed.

## What Changes

- Launch Debate from a `debate` Board card. Collect independent ideas once, each on its own run-local card.
- In each round peers explain objections and resolution criteria, authors defend, revise or withdraw, and critics give verdicts. Participants can then propose ideas inspired by the exchange.
- Pause between rounds so the user can close ideas with reasons, add constraints or ask questions before continuing.
- Publish surviving ideas, reasoned withdrawals and unresolved disputes when the limit is reached or a round adds no arguments or ideas.
- Exclude assigned pro/contra sides, scoring and automatic selection of a winner.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` adds Debate launch, capability checks and result history.
- `scenario-runs` defines idea states, rounds, human intervention, stopping and publication.
- `turn-selection` preserves the initiating message and busy session across Debate pauses.

## Impact

Depends on the archived `add-scenario-runs-ideas` foundation. Extend the v1 contract and HTTP conformance tests, Python core, scenario execution and SQLite storage, generated WebUI client, Board and chat views, and reference docs. No new dependencies are planned.
