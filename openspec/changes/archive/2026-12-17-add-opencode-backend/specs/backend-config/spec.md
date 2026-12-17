# Spec Delta

## ADDED Requirements

### Requirement: OpenCode is configured by backend ID

The registry SHALL accept the opt-in `opencode` kind in layered TOML and managed PATCH. Its options SHALL be `base_url`, an optional default `model`, positive finite connect and read timeouts, per-ID enablement and credential settings. Startup SHALL make no OpenCode network requests.

#### Scenario: Start with a legacy or absent managed file

- **WHEN** no active startup layer defines an OpenCode backend
- **THEN** startup succeeds without credentials and registers no OpenCode runtime backend
- **AND** the existing default backend selection continues to apply

#### Scenario: Start without a default model

- **WHEN** an enabled OpenCode entry has a usable credential and omits `model`
- **THEN** the CLI and server register its ID and the model catalog remains available

#### Scenario: Start with a disabled entry

- **WHEN** a syntactically valid OpenCode entry has `enabled = false` and no usable credential
- **THEN** it remains discoverable as disabled and startup skips provider initialization

### Requirement: OpenCode credentials follow managed configuration rules

An enabled OpenCode entry SHALL require a nonblank `api_key` or a nonblank value referenced by `api_key_env`. A nonblank direct key SHALL take precedence. A direct key SHALL be write-only through managed PATCH. Resolved environment values SHALL never be persisted, and credentials SHALL be masked in configuration reads, inventory and audit records.

#### Scenario: Resolve an environment reference

- **WHEN** an enabled entry sets `api_key_env = "OPENCODE_API_KEY"` and that variable has a nonblank value
- **THEN** requests use its value and configuration reads show the variable name

#### Scenario: Stage a direct key and restart

- **WHEN** an authorized operator stages a new OpenCode ID and direct key with the current managed revision
- **THEN** the pending configuration masks the key and the backend is registered after restart
- **AND** a nonblank direct key takes precedence over an environment reference

#### Scenario: Missing credential for an enabled entry

- **WHEN** startup or managed PATCH would leave an enabled OpenCode entry without a usable credential
- **THEN** the operation fails with a safe option diagnostic
- **AND** an invalid PATCH leaves the managed file unchanged
