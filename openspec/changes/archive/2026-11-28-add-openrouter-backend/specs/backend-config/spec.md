# Spec Delta

## ADDED Requirements

### Requirement: OpenRouter is configured by backend ID

The registry SHALL accept the opt-in `openrouter` kind in layered TOML and managed PATCH. Its options SHALL include an optional default model, positive finite connect and read timeouts, per-ID enablement, and credential settings. Startup SHALL make no OpenRouter network requests.

#### Scenario: Start with a legacy or absent managed file

- **WHEN** no active startup layer defines an OpenRouter backend
- **THEN** startup succeeds without credentials and registers no OpenRouter runtime backend
- **AND** the existing default backend selection continues to apply

#### Scenario: Start without a default model

- **WHEN** an enabled OpenRouter entry has a usable credential and omits `model`
- **THEN** the CLI and server register its ID and the model catalog remains available

#### Scenario: Start with a disabled entry

- **WHEN** a syntactically valid OpenRouter entry has `enabled = false` and no usable credential
- **THEN** it remains discoverable as disabled and startup skips provider initialization

### Requirement: OpenRouter credentials follow managed configuration rules

An enabled OpenRouter entry SHALL require a nonblank `api_key` or a nonblank value referenced by `api_key_env`. A nonblank direct key SHALL take precedence. A direct key SHALL be write-only through managed PATCH. Resolved environment values SHALL never be persisted, and credentials SHALL be masked in configuration reads, inventory, and audit records.

#### Scenario: Resolve an environment reference

- **WHEN** an enabled entry sets `api_key_env = "OPENROUTER_API_KEY"` and that variable has a nonblank value
- **THEN** requests use its value and configuration reads show the variable name

#### Scenario: Stage a direct key and restart

- **WHEN** an authorized operator stages a new OpenRouter ID and direct key with the current managed revision
- **THEN** the pending configuration masks the key and the backend is registered after restart
- **AND** a nonblank direct key takes precedence over an environment reference

#### Scenario: Missing credential for an enabled entry

- **WHEN** startup or managed PATCH would leave an enabled OpenRouter entry without a usable credential
- **THEN** the operation fails with a safe option diagnostic
- **AND** an invalid PATCH leaves the managed file unchanged

## MODIFIED Requirements

### Requirement: Secrets are referenced, never stored

Backend credentials SHALL be referenced by environment variable name (`api_key_env`), except where a backend explicitly supports a direct `api_key`. Resolved environment values MUST NOT be written to the configuration file. Secret values MUST NOT appear in logs, events, or error messages.

#### Scenario: Secret resolved from the environment

- **WHEN** a backend entry names `api_key_env = "OLLAMA_API_KEY"` and that variable is set
- **THEN** the backend receives the secret value
- **AND** the value never appears in the configuration file or in log output

#### Scenario: Missing secret variable

- **WHEN** an enabled backend requires an environment-backed credential and the named variable is not set
- **THEN** startup fails with a message naming the variable
- **AND** the process exits with code 2
