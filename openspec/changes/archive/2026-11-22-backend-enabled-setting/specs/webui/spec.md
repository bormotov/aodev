# Spec Delta

## ADDED Requirements

### Requirement: Backends tab edits startup enablement

When the API returns a backend's `enabled` option, System SHALL show it in that backend's group and offer a labelled boolean switch in its configuration editor when managed editing is available. The option's running value, pending change, and override indicator SHALL use the existing configuration flows. The runtime reason SHALL remain visible alongside the setting whenever the server supplies it.

#### Scenario: Disable a backend through System

- **WHEN** a user opens the editor for an enabled backend, turns the switch off and saves
- **THEN** the UI sends `enabled: false` for the selected ID with the current strong revision
- **AND** the row shows the running value, pending value and restart notice returned by the API

#### Scenario: Re-enable a backend with a runtime reason

- **WHEN** the server exposes an editable `enabled: false` and a disablement reason
- **THEN** the user can stage `enabled: true` for that ID using the switch
- **AND** the running disablement reason stays visible until the startup snapshot changes

#### Scenario: Backend is configured-enabled but unavailable

- **WHEN** a backend has a configured value of `true` and the server reports a failed startup prerequisite
- **THEN** the UI displays the boolean as enabled and also displays the runtime reason

#### Scenario: Managed editing is unavailable

- **WHEN** the server supplies the option but editing is unavailable
- **THEN** System shows its running value without an edit control
