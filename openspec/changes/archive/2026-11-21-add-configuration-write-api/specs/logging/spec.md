# Logging Delta

## MODIFIED Requirements

### Requirement: Normal log levels never contain prompt or tool content

Records at `INFO` and above MUST carry only identifiers, counts, step numbers, durations and outcomes, with sanitized configuration option values permitted in configuration change records. Message content, prompts and tool arguments MUST appear only at `DEBUG` level.

#### Scenario: Prompt text stays out of info records

- **WHEN** a turn runs with a distinctive prompt at `INFO` level
- **THEN** the log file does not contain that prompt text
- **AND** it contains the session identifier and turn outcome instead

## ADDED Requirements

### Requirement: Managed configuration writes produce safe audit records

PATCH SHALL emit one `INFO` change record per committed option with the key and safe old and new values. It SHALL emit one `INFO` record summarizing the write and backup outcome for each persistence attempt, including a no-op. Secret values MUST be omitted at every level.

#### Scenario: A patch changes a public value and a credential

- **WHEN** a patch updates a port and a credential-bearing option
- **THEN** the log records both option identities and the old and new port
- **AND** neither credential is present in the logs
- **AND** one record reports the write and backup outcome

#### Scenario: The managed file is unchanged

- **WHEN** a successful patch has no stored changes
- **THEN** the log records that persistence was skipped and emits no option change records
