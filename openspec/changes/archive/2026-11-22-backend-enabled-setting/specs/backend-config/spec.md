# Spec Delta

## MODIFIED Requirements

### Requirement: Backends are named resources

The system SHALL represent each inference backend as a named resource with an opaque string
identifier, a kind, and kind-specific parameters. An agent SHALL refer to a backend by that
identifier. No node, host or placement concept may appear in a backend definition.

#### Scenario: Backend selected by identifier

- **WHEN** an agent is configured with a backend identifier that exists in the configuration and the backend is available
- **THEN** the turn runs against that backend
- **AND** no node or host field is required

#### Scenario: Identifiers are opaque

- **WHEN** a backend identifier is any non-empty string
- **THEN** it is accepted without requiring a host or path convention

## ADDED Requirements

### Requirement: Backend enablement is configurable per ID

Each `[[backends]]` entry SHALL support a boolean `enabled` setting that defaults to `true` for every kind. The setting SHALL follow existing per-ID source precedence and SHALL belong to the ID across kind changes.

#### Scenario: A legacy entry omits enabled

- **WHEN** a configured backend has no explicit `enabled` value in any startup layer
- **THEN** its effective setting is `true` from the built-in default

#### Scenario: A later layer changes the kind or the setting

- **WHEN** a later file changes the kind of an ID that was disabled in an earlier file
- **THEN** that ID remains configured with `enabled = false` unless the later file explicitly sets `enabled`
- **AND** unrelated backend IDs retain their settings

#### Scenario: TOML supplies a non-boolean value

- **WHEN** a file sets `enabled` to a number or string
- **THEN** startup reports a configuration error identifying the option

### Requirement: Configured-disabled backends cannot run inference

A backend with an effective `enabled = false` SHALL retain its identity and options. Startup SHALL skip that backend's provider initialization. Readiness SHALL report that it is disabled by configuration, and attempts to generate with its ID SHALL fail as backend unavailable.

#### Scenario: A configured-disabled backend remains discoverable

- **WHEN** a regular server starts with `enabled = false` for an ID
- **THEN** the server lists it, returns its backend details and reports `ok: false` with a safe configuration reason when it is checked
- **AND** a turn targeting it fails with backend error kind `unavailable`

#### Scenario: The default backend is disabled

- **WHEN** startup resolves the default backend with `enabled = false`
- **THEN** the server can start and backend checks remain available
- **AND** a turn targeting the default ID reports that it is unavailable without rerouting to another backend
