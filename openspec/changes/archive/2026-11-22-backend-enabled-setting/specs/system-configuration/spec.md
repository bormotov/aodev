# Spec Delta

## MODIFIED Requirements

### Requirement: Runtime disablement is separate from configured values

The configuration response SHALL attach runtime state and a safe reason to the affected option or component when its startup configuration or a startup platform or prerequisite check disables it. Its configured values and their provenance SHALL remain visible subject to redaction.

#### Scenario: Apple backend is unavailable on the startup platform

- **WHEN** the configured Apple Foundation Models backend is disabled by its startup platform check
- **THEN** its runtime state reports the disablement and explains the platform prerequisite
- **AND** its configured values and their sources remain present

#### Scenario: A backend is disabled through its setting

- **WHEN** the backend starts with an effective `enabled = false`
- **THEN** its runtime state is `disabled` and the reason identifies configuration as the cause
- **AND** the configured value remains visible as `false` with its winning source

## ADDED Requirements

### Requirement: Managed backend enablement is visible and writable

GET SHALL include a boolean startup option with `key: ["enabled"]`, its `backend_id`, and its winning source for every configured backend. PATCH SHALL accept a boolean or a managed removal specified as `null` for that option by ID and SHALL use the existing managed revision, validation, precedence and restart rules.

#### Scenario: A configured-enabled backend fails a prerequisite

- **WHEN** startup resolves `enabled = true` and disables the backend because a prerequisite is missing
- **THEN** GET returns `true` for the option and a separate runtime disabled state with the prerequisite reason

#### Scenario: Stage a per-backend toggle

- **WHEN** an authorized client sends a valid strong revision and `{"backends":[{"id":"stub","enabled":false}]}` for an enabled backend
- **THEN** PATCH stages `false` for that ID and reports that restart is required
- **AND** subsequent GET reports the startup value `true` with `pending_value: false`
- **AND** after restart GET reports `false` as the startup value if no later source overrides it

#### Scenario: Stage enablement for a disabled backend

- **WHEN** an authorized client patches `enabled: true` for a configured-disabled backend
- **THEN** PATCH stages `true` using the same revision and precedence rules
- **AND** the running disablement reason remains visible until restart

#### Scenario: Reset the managed setting

- **WHEN** PATCH supplies `enabled: null` for an ID with a stored setting
- **THEN** the managed layer removes the setting
- **AND** the next startup uses the default `true` or the winning value from a later source

#### Scenario: An invalid value is rejected atomically

- **WHEN** PATCH supplies a string or number for `enabled`
- **THEN** the server returns `400 validation_error` identifying the option and preserves the managed file and revision
