# Spec Delta

## MODIFIED Requirements

### Requirement: The harness offers memory saving at session lifecycle boundaries

The regular server SHALL offer a save pass when a successful turn returns a session to idle. The regular CLI SHALL offer it when a successful single-turn invocation ends or chat ends normally after successful activity. A harness that automatically compacts or truncates live conversation context SHALL offer the pass before that reduction removes new activity. An explicit compact command SHALL apply the compaction memory requirement below.

#### Scenario: A server turn finishes successfully

- **WHEN** an enabled session completes a successful server turn with new committed activity
- **THEN** the turn completes normally and the harness offers that activity to the save pass

#### Scenario: Normal CLI exit

- **WHEN** an enabled persistent `run` completes successfully or an enabled persistent `chat` reaches EOF or a blank line after a successful turn
- **THEN** the harness offers a save pass before the command exits

#### Scenario: Context reduction

- **GIVEN** a harness with an automatic live context reduction path and eligible new activity about to be removed from context
- **WHEN** the harness reaches that path
- **THEN** it offers the save pass the affected activity before reducing the context
- **AND** the reduction proceeds when the bounded pass finishes, fails, or times out

## ADDED Requirements

### Requirement: Explicit compaction saves removed activity once

Explicit compaction SHALL use the harness memory write path with session-derived scope and provenance, secret redaction, and exact-text deduplication. A lifecycle save already recorded as covering the same removed activity SHALL satisfy the save for that activity. The harness SHALL coordinate overlapping saves across retries and concurrent execution.

#### Scenario: The explicit command saves the summary

- **WHEN** compact reduces activity without a covering lifecycle save
- **THEN** it writes a summary of the uncovered removed activity as project memory for a project session or system memory for a projectless session
- **AND** it records the originating session, agent, and other known provenance and applies redaction before deduplication
- **AND** the explicit write is independent of the automatic save setting and agent memory tool selection

#### Scenario: A lifecycle save already covered the activity

- **WHEN** a lifecycle save made a successful memory mutation that recorded coverage for the removed range
- **THEN** compact uses that outcome without another memory write for that range
- **AND** partial coverage leaves the remaining removed activity eligible for the explicit save

#### Scenario: A save offer had no successful write

- **WHEN** a prior pass merely claimed the activity or completed without saving it
- **THEN** that prior pass does not satisfy the explicit save requirement

#### Scenario: A later lifecycle trigger overlaps compact

- **WHEN** removed activity was already covered by a completed explicit save
- **THEN** a subsequent lifecycle pass does not offer that activity again
- **AND** newer unsaved activity remains eligible under the existing save settings
