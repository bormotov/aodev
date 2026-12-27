# Proposal

## Why

A plan can look ready to implement while reviewers still disagree about a critical detail. A single draft with attributable comments lets the team see what changed, what remains disputed and which risks the user accepted.

## What Changes

- Add a Review card type. Start with the document in the card description and choose one draft holder from two to four participants.
- Have the other members flag blockers and suggestions. The holder answers every comment and returns the revised document. Only the original reviewer or the user can close a blocker.
- Record every user closure as an accepted risk in one action. Author closure records resolution.
- Run rounds automatically until no blockers remain or the round limit is reached. Let users inspect progress and stop at any time.
- Publish the final draft, outstanding disagreements and accepted risks together without editing the source card.
- Exclude debate, shared editing and automatic implementation.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` adds Review launch settings, capability gating and history.
- `scenario-runs` defines review rounds, comment ownership, decisions and publication.
- `turn-selection` schedules repeated review turns for the same input.

## Impact

Depends on the archived `add-scenario-runs-ideas` change. Extend the v1 HTTP contract and conformance fixtures, Python core, server and SQLite store, generated clients, Board and chat views, and reference docs. Reuse existing inference backends and project result storage. No new package dependency is planned.
