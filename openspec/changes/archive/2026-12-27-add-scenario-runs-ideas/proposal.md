# Proposal

## Why

Group chat collects independent answers but leaves the user to spot duplicates, compare trade-offs and carry conclusions into the next task. A structured Ideas run makes that comparison reproducible and saves it with the work.

## What Changes

- Add an `ideas` card type for two to four participants. Let users set the maximum proposals per participant at launch, defaulting to three.
- Define a fixed sequence of private proposals, anonymous model-assisted grouping, independent scoring and publication. Validate groups in code and preserve every original and its authorship.
- Exclude all authors from scoring their own options. Compute rankings in code using mean scores on a 1–5 scale. Show the range, strongest objections, authors and any unscored ideas.
- Show phase progress and Stop in chat. Continue after individual failures and disclose missing contributions.
- Save the final document on the run and allow explicit attachment to any later run in that project.
- Exclude other scenarios, user-defined scenarios, slash commands and automatic board moves.

## Capabilities

### New Capabilities

- `scenario-runs` defines phase execution, isolation, scoring, progress, termination and reusable results for Ideas.

### Modified Capabilities

- `project-kanban-board` extends task types, participant selection, run admission and history with Ideas and optional project result input.
- `turn-selection` distinguishes ordinary serial answers from repeated, phase-specific turns for one scenario input.

## Impact

Build on the completed `add-task-run-mode` change and its `project-board-runs` capability. Extend v1 schemas and HTTP conformance, Python domain and runtime, SQLite storage, generated clients, Board and chat UI, and reference docs. Use existing inference backends and dependencies.
