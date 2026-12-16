# Spec Delta

## ADDED Requirements

### Requirement: Agents retain zero or one role and sparse exceptions
An agent SHALL support one optional active role by ID and independently saved overrides with or without membership. Switching or clearing the role SHALL retain every individual choice. Existing agent visibility rules SHALL remain independent of role selection.

#### Scenario: Change and remove membership
- **WHEN** an agent explicitly disables a role integration and later changes and clears its role
- **THEN** the integration stays disabled and other inherited settings follow the new parent after each operation

#### Scenario: Reject multiple roles
- **WHEN** a client supplies multiple role IDs or an unavailable role
- **THEN** the entire update fails without changing the agent

### Requirement: Upgrade by difference exactly once
Existing active and archived agents SHALL gain no role. Only settings differing from the upgrade release defaults SHALL become overrides, including explicit exclusions from enabled defaults. Migration SHALL retain ordered selections, unresolved references and context bindings. Later upgrades SHALL preserve explicit choices even when defaults match.

#### Scenario: Default-on item absent from old selection
- **WHEN** a legacy agent selected only memory read and search
- **THEN** the other three memory tools are explicitly disabled and read and search inherit

#### Scenario: Restart after a later pin
- **WHEN** an operator pins an inherited value and the store reopens
- **THEN** the pin remains present and a subsequent role change cannot replace it
