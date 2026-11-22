# backend-config Specification

## Purpose

Defines how inference backends become named, configurable resources: the TOML configuration file,
option and environment precedence, secret indirection, the kind-to-factory registry, and startup
validation, so the same loop can run against the stub or a real backend without code changes.

## Requirements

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

### Requirement: Secrets are referenced, never stored

The configuration file MUST reference a secret only by the name of an environment variable
(`api_key_env`). The resolved secret MUST NOT be written to the configuration file, logs, events or
error messages.

#### Scenario: Secret resolved from the environment

- **WHEN** a backend entry names `api_key_env = "OLLAMA_API_KEY"` and that variable is set
- **THEN** the backend receives the secret value
- **AND** the value never appears in the configuration file or in log output

#### Scenario: Missing secret variable

- **WHEN** a backend entry references an environment variable that is not set
- **THEN** startup fails with a message naming the variable
- **AND** the process exits with code 2

### Requirement: Backend kinds are resolved through a registry

A backend registry SHALL map a kind string to a factory that builds the backend from its parameters.
The initial kinds MUST be `stub`, `ollama` and `llamacpp`. An unknown kind MUST fail startup rather
than fall back to another backend.

#### Scenario: Known kinds

- **WHEN** the configuration declares backends of kind `stub`, `ollama` and `llamacpp`
- **THEN** all entries are resolved to their respective implementations

#### Scenario: Unknown kind

- **WHEN** the configuration declares a backend with an unregistered kind
- **THEN** startup fails with a message naming the kind
- **AND** the process exits with code 2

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

### Requirement: Model can be specified by Hugging Face Hub name

The `model` parameter accepts a Hugging Face Hub model ID (e.g. `meta-llama/Llama-2-7b-chat-hf`) and resolves it to a local GGUF file via the Hugging Face Hub cache. If `model_path` is also specified, it takes precedence over `model`.

#### Scenario: Model specified by Hub ID

- **WHEN** a `llamacpp` entry specifies `model = "meta-llama/Llama-2-7b-chat-hf"` without `model_path`
- **THEN** the model is resolved via the HF cache and loaded on first use

#### Scenario: model_path takes precedence over model

- **WHEN** a `llamacpp` entry specifies both `model_path` and `model`
- **THEN** `model_path` is used and `model` is ignored

### Requirement: `llama-cpp-python` is a required dependency

`llama-cpp-python` SHALL remain a required dependency of `aodev-inference`, installed by default. The library SHALL be imported lazily when a configured model requires a llama.cpp backend instance.

#### Scenario: Dependency present

- **WHEN** `llama-cpp-python` is installed
- **THEN** the system starts and configured llama.cpp models can be used

#### Scenario: Dependency missing

- **WHEN** the dependency is missing and a llama.cpp backend with a model input is built
- **THEN** startup fails with a message naming the dependency and installation guidance, with exit code 2

### Requirement: Apple backend configuration

The backend registry SHALL accept `apple-fm` with optional supported model options and a positive
`max_sessions`, defaulting to 16. The SDK SHALL be a platform-marked optional extra and imported
lazily.

#### Scenario: Missing optional dependency
- **WHEN** an Apple backend is selected without its SDK installed
- **THEN** startup or the backend check reports the missing extra and installation guidance
