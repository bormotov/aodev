# Spec Delta

## MODIFIED Requirements

### Requirement: `aodev backends check` reports backend readiness

`aodev backends check ID` SHALL run the selected backend's readiness check and write a human-readable
result to stderr. It MUST exit with code 0 when the backend reports ready and code 1 when it does not.
An unknown identifier MUST exit with code 2.

#### Scenario: Ready backend

- **WHEN** the selected backend reports ready
- **THEN** stderr contains a success detail
- **AND** the exit code is 0

#### Scenario: Unready backend

- **WHEN** the selected backend reports a failure such as a missing model
- **THEN** stderr contains the failure detail
- **AND** the exit code is 1

#### Scenario: Unknown identifier

- **WHEN** the identifier does not name a configured backend
- **THEN** the command exits with code 2
- **AND** no readiness check runs

## ADDED Requirements

### Requirement: `backends check` can load the model

`aodev backends check ID --load` SHALL load the model for a `llamacpp` backend and report load time
and whether GPU offload is supported. Without `--load`, the model is never loaded. For backends that
do not load models, `--load` has no effect.

#### Scenario: Check with load for llamacpp

- **WHEN** `backends check ID --load` runs against a `llamacpp` backend
- **THEN** the model is loaded and load time is reported
- **AND** GPU offload support is reported
- **AND** the exit code is 0 when loading succeeds

#### Scenario: Check without load never loads

- **WHEN** `backends check ID` runs against a `llamacpp` backend
- **THEN** no model file is opened

### Requirement: `hf cache list` lists Hugging Face cache models

`aodev hf cache list` SHALL list models present in the Hugging Face Hub cache (model IDs, file sizes, paths), mirroring the output of the native `hf cache list` command. It MUST NOT start a turn, contact a backend, or require a model.

#### Scenario: Listing cached models

- **WHEN** `hf cache list` runs with cached Hugging Face models
- **THEN** stderr contains one line per cached model with model ID, size, and path
- **AND** the exit code is 0

#### Scenario: Empty cache

- **WHEN** `hf cache list` runs with no cached Hugging Face models
- **THEN** stderr contains an empty or informational message
- **AND** the exit code is 0
