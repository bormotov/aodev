# Backend Configuration Delta

## MODIFIED Requirements

### Requirement: Backends are configured in TOML

The managed file and each explicit TOML source SHALL support `[[backends]]` entries keyed by opaque `id`, with `kind` and kind-specific options. Later layers SHALL override supplied options for that id and preserve other backend entries. A new id SHALL name a kind. Changing the kind for an existing id SHALL use the new kind's defaults and discard previous kind-specific values.

#### Scenario: Backend options merge by id

- **WHEN** an earlier layer gives a backend an endpoint and a model and a later layer sets only its model for the same id
- **THEN** the endpoint is preserved and the later model wins
- **AND** entries for other ids remain configured

#### Scenario: Option beats environment beats default

- **WHEN** a legacy `AODEV_CONFIG` value or a working-directory `./aodev.toml` exists
- **THEN** only the managed file and file paths explicitly supplied with `--config` can contribute file settings

#### Scenario: Missing default file falls back to the stub

- **WHEN** startup uses code defaults alone
- **THEN** it configures the stub, Ollama, llama.cpp and Apple Foundation Models backend kinds as enabled
- **AND** the stub remains the default selected backend for an offline turn

#### Scenario: Missing explicitly selected file is an error

- **WHEN** any `--config` input does not exist
- **THEN** startup reports that path and exits with code 2

### Requirement: Invalid configuration fails at startup

Malformed TOML, duplicate backend ids within one source, unknown kinds, missing required identity fields, and invalid option values SHALL fail startup with a source-aware error and exit code 2. Unset model inputs for backends that need external data are valid configuration. Those backends SHALL remain configured and report that the required model input is missing on check or selection for generation.

#### Scenario: Malformed file

- **WHEN** a config source is not valid TOML
- **THEN** startup fails with a message identifying the file and exits with code 2

#### Scenario: Duplicate identifier

- **WHEN** two entries in one file share an identifier
- **THEN** startup fails with a message naming the duplicate and exits with code 2

#### Scenario: Missing required parameter

- **WHEN** a file introduces a new backend id without a kind
- **THEN** startup fails with a message naming the missing parameter and exits with code 2

#### Scenario: Missing model parameters

- **WHEN** Ollama has no model or llama.cpp has neither a model nor a model path
- **THEN** the application can start, list that backend, and run a stub turn without attempting a model download
- **AND** checking or using that backend reports a missing model input

### Requirement: `llama-cpp-python` is a required dependency

`llama-cpp-python` SHALL remain a required dependency of `aodev-inference`, installed by default. The library SHALL be imported lazily when a configured model requires a llama.cpp backend instance.

#### Scenario: Dependency present

- **WHEN** `llama-cpp-python` is installed
- **THEN** the system starts and configured llama.cpp models can be used

#### Scenario: Dependency missing

- **WHEN** the dependency is missing and a llama.cpp backend with a model input is built
- **THEN** startup fails with a message naming the dependency and installation guidance, with exit code 2
