# Spec Delta

## MODIFIED Requirements

### Requirement: Agents retain explicit memory tool selections

Each agent SHALL persist an independently selectable subset of `memory_read`, `memory_add`, `memory_update`, and `memory_delete`. Omission on create SHALL inherit role or release defaults. Omission on update SHALL preserve the selection and an empty array SHALL clear it. Unknown or duplicate names and null SHALL be rejected atomically.

#### Scenario: Agents have different permissions in the same project

- **WHEN** one agent has only read selected and another agent has all four permissions selected
- **THEN** the first agent can only list, search and read through memory tools while the second can also mutate memory

#### Scenario: A selection survives reopening

- **WHEN** an operator saves a selection and reopens the store
- **THEN** agent reads return the saved selection and a resumed session uses it on its next turn

### Requirement: Operators can configure memory tools through Agent management

A supporting server SHALL advertise `agent-memory-tools` in discovery and expose `memory_tools` on Agent create, read, list, and patch through the existing authenticated Agent operations. The WebUI agent editor SHALL offer one read choice and individual add, update and delete choices when that capability is advertised and retain edit compatibility with servers that omit it.

#### Scenario: An operator enables a read-only subset

- **WHEN** the operator selects only the read permission in the agent editor and saves
- **THEN** reopening the editor shows that choice and only list, search and read are selected

#### Scenario: A legacy server omits the capability

- **WHEN** the WebUI connects to a server that omits `agent-memory-tools`
- **THEN** the editor omits those controls and sends no `memory_tools` field

### Requirement: Upgrade by difference exactly once
Existing active and archived agents SHALL gain no role. Only settings differing from the upgrade release defaults SHALL become overrides, including explicit exclusions from enabled defaults. Migration SHALL retain ordered selections, unresolved references and context bindings. Later upgrades SHALL preserve explicit choices even when defaults match.

#### Scenario: Default-on item absent from old selection
- **WHEN** a legacy agent selected only memory read and search
- **THEN** the other three memory tools are explicitly disabled and the combined read permission inherits

#### Scenario: Restart after a later pin
- **WHEN** an operator pins an inherited value and the store reopens
- **THEN** the pin remains present and a subsequent role change cannot replace it

## ADDED Requirements

### Requirement: Consolidate stored read choices once

Upgrades SHALL give active and archived agents and roles the logical OR of their former effective read and search choices, preserving inheritance where neither was overridden and keeping explicit choices pinned. They SHALL remove the search key and preserve unrelated settings, ordering of unrelated items and role membership.

#### Scenario: A child differs from its parent
- **WHEN** both parent permissions are false and the agent enabled only search
- **THEN** the role denies read and the agent retains an explicit read grant after reopening

#### Scenario: Both disabled
- **WHEN** an agent previously disabled both operations
- **THEN** it keeps an explicit read denial and a subsequent restart preserves later edits
