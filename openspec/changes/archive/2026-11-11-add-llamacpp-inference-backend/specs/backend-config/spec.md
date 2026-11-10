# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
