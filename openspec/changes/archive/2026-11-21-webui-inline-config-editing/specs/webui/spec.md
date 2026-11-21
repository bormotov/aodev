# WebUI Spec Delta

## ADDED Requirements

### Requirement: System shows effective configuration options

System SHALL display the configuration options returned by a server advertising `system-configuration`. Each row SHALL show the option name, running value and source badge. Backend options SHALL identify their backend. The UI SHALL preserve API masking and render values as text.

#### Scenario: Display a configuration snapshot

- **WHEN** the response contains options from `default`, `managed`, `config:<path>`, `env` and `cli`
- **THEN** each row shows the corresponding badge using `config` for an explicit file and provides its path as source detail
- **AND** the user can distinguish options with the same key on different backends

#### Scenario: Server does not advertise configuration reads

- **WHEN** System opens on a compatible server without `system-configuration`
- **THEN** it displays its existing service information without requesting the configuration snapshot

### Requirement: System shows overrides and pending changes

A row SHALL mark staged changes, show the running and pending values, and indicate that staged settings take effect after restart subject to source precedence. System SHALL display a notice with the number of options reported as pending.

#### Scenario: A stored setting is overridden

- **WHEN** a write reports `overridden_by` or a reloaded row has a stored pending value with an explicit file, environment or CLI as its winning source
- **THEN** the row identifies the override source and explains that it takes precedence over the stored value

#### Scenario: Pending removal or masked change

- **WHEN** the server includes `pending_value` as null for a removal or returns the same mask for distinct running and pending secrets
- **THEN** the row shows a pending removal or a masked pending change, respectively
- **AND** each option counts once in the restart notice

#### Scenario: No pending changes

- **WHEN** the snapshot contains no pending option
- **THEN** System omits the restart notice

### Requirement: Eligible options can be edited individually

System SHALL expose a labelled edit icon for each option with a supported scalar editor and write access. Activating it SHALL open a keyboard-operable dialog for that option with a labelled text field, numeric field or switch, and optional help. The dialog SHALL support Reset to default by sending null as the option value.

#### Scenario: Choose the editor

- **WHEN** the user opens an eligible option
- **THEN** the editor uses the API type when available or infers the type from the default value
- **AND** list, structured and unsupported options remain visible without edit controls

#### Scenario: Edit a secret

- **WHEN** the user opens an editable secret or a credential-bearing value has been masked
- **THEN** the write-only field starts empty and never receives the running value, stored value or mask as input
- **AND** saving the still-empty field does not replace the saved value

#### Scenario: Save or reset one option

- **WHEN** the user submits a value or chooses Reset to default
- **THEN** the UI sends one managed option in `PATCH /v1/system/config` with the corresponding strong revision in `If-Match`
- **AND** it includes the backend ID when targeting a backend option
- **AND** a reset explains that a higher-priority source can still supply the running value

### Requirement: System handles managed option save results

System SHALL close the dialog on success and refresh the displayed option and restart notice. It SHALL keep the dialog open on validation and revision errors and identify the outcome beside the edited field or within the dialog.

#### Scenario: Validation fails

- **WHEN** PATCH returns `400 validation_error`
- **THEN** safe validation information appears by the field and the user can revise the input

#### Scenario: Managed configuration changed concurrently

- **WHEN** PATCH returns `412 config_conflict`
- **THEN** the dialog explains the conflict and reloads the latest values and ETag
- **AND** submitting again requires an explicit user action after the reload

#### Scenario: Successful save

- **WHEN** PATCH succeeds
- **THEN** the dialog closes and the row reflects the saved and running values, override and pending state reported by the API
- **AND** a no-op does not add a pending change

### Requirement: System explains read-only configuration

System SHALL display available configuration values and explain when editing is unavailable. It SHALL withhold edit controls when write support or a usable revision is absent, and when a write is rejected with `config_read_only`.

#### Scenario: Startup disabled managed writes

- **WHEN** a server advertising managed writes returns `403 config_read_only` for an edit
- **THEN** System explains that managed editing is read-only for this run and hides or disables further edit actions on that connection while System is open
