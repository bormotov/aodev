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

- **WHEN** an agent is configured with a backend identifier that exists in the configuration
- **THEN** the turn runs against that backend
- **AND** no node or host field is required

#### Scenario: Identifiers are opaque

- **WHEN** a backend identifier is any non-empty string
- **THEN** it is accepted without requiring a host or path convention

### Requirement: Backends are configured in TOML

Backend configuration MUST be read from a TOML file whose `[[backends]]` entries carry an `id`, a
`kind` and kind-specific keys. The path MUST default to `./aodev.toml`, be overridable by
`AODEV_CONFIG`, and be overridable again by a command-line `--config` option.

#### Scenario: Option beats environment beats default

- **WHEN** `AODEV_CONFIG` names one file and `--config` names another
- **THEN** the file named by the option is loaded
- **AND** without the option the environment path is loaded
- **AND** without either the default `./aodev.toml` is loaded

#### Scenario: Missing default file falls back to the stub

- **WHEN** no configuration file exists at the default path and neither the option nor the
  environment variable names one
- **THEN** a built-in configuration exposing only the stub backend is used
- **AND** a turn can still run offline

#### Scenario: Missing explicitly selected file is an error

- **WHEN** `--config` or `AODEV_CONFIG` names a path that does not exist
- **THEN** startup fails with a message naming the path
- **AND** the process exits with code 2
- **AND** the built-in stub configuration is not silently substituted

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

Malformed TOML, duplicate backend identifiers, missing required parameters and invalid parameter
values MUST fail before any turn runs, with a clear message and exit code 2.

#### Scenario: Malformed file

- **WHEN** the configuration file is not valid TOML
- **THEN** startup fails with a message identifying the file
- **AND** the process exits with code 2

#### Scenario: Duplicate identifier

- **WHEN** two backend entries share an identifier
- **THEN** startup fails with a message naming the duplicate
- **AND** the process exits with code 2

#### Scenario: Missing required parameter

- **WHEN** a `llamacpp` entry omits both `model_path` and `model`
- **THEN** startup fails with a message naming the missing parameter
- **AND** the process exits with code 2

### Requirement: Model can be specified by Hugging Face Hub name

The `model` parameter accepts a Hugging Face Hub model ID (e.g. `meta-llama/Llama-2-7b-chat-hf`) and resolves it to a local GGUF file via the Hugging Face Hub cache. If `model_path` is also specified, it takes precedence over `model`.

#### Scenario: Model specified by Hub ID

- **WHEN** a `llamacpp` entry specifies `model = "meta-llama/Llama-2-7b-chat-hf"` without `model_path`
- **THEN** the model is resolved via the HF cache and loaded on first use

#### Scenario: model_path takes precedence over model

- **WHEN** a `llamacpp` entry specifies both `model_path` and `model`
- **THEN** `model_path` is used and `model` is ignored

### Requirement: `llama-cpp-python` is a required dependency

`llama-cpp-python` is a required dependency of `aodev-inference`, installed by default. The library is imported lazily, only when a `llamacpp` backend is actually created.

#### Scenario: Dependency present

- **WHEN** `llama-cpp-python` is installed
- **THEN** the system starts and runs normally

#### Scenario: Dependency missing

- **WHEN** `llama-cpp-python` is not installed
- **THEN** startup fails with a clear message naming the dependency and install documentation, with exit code 2

### Requirement: Apple backend configuration

The backend registry SHALL accept `apple-fm` with optional supported model options and a positive
`max_sessions`, defaulting to 16. The SDK SHALL be a platform-marked optional extra and imported
lazily.

#### Scenario: Missing optional dependency
- **WHEN** an Apple backend is selected without its SDK installed
- **THEN** startup or the backend check reports the missing extra and installation guidance
