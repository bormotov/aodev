# Agent System Information Opt-in

## ADDED Requirements

### Requirement: Agents retain a system information tools opt-in

Each Agent SHALL persist a boolean `system_information_enabled`. Missing values on create or in older records SHALL mean false. Updates SHALL preserve the setting when omitted, accept false to disable it, and reject null and non-boolean values atomically. Existing sessions SHALL use the saved setting on their next turn.

#### Scenario: Older agents coexist with opted-in agents
- **WHEN** an operator enables the setting on one Agent and reopens the store
- **THEN** the edited Agent retains its opt-in and older unedited Agents resolve to false

#### Scenario: An Agent edit omits or clears the setting
- **WHEN** an operator edits another field and later sets the opt-in to false
- **THEN** the first edit preserves the setting and the second disables it for subsequent turns

#### Scenario: An Agent edit supplies an invalid value
- **WHEN** an operator supplies null or a non-boolean value alongside a valid name change
- **THEN** the entire edit is rejected and the prior configuration is preserved
