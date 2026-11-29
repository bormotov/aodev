# Spec Delta

## ADDED Requirements

### Requirement: Supported backend kinds are seeded when startup saves configuration

Regular serve with managed saving enabled SHALL append one disabled entry with code-defined defaults for each supported kind absent from the merged defaults and file layers. Seed IDs SHALL be deterministic and avoid collisions with all configured IDs. Seeded entries SHALL follow the existing per-ID enablement and availability rules.

#### Scenario: A runtime adds a backend kind

- **WHEN** a regular writable serve starts with an older managed file and a supported kind has no entry
- **THEN** the process and saved file include one entry for that kind with `enabled = false`
- **AND** startup skips provider initialization and requires no credentials solely for that seed

#### Scenario: An existing entry already represents the kind

- **WHEN** a built-in default or file layer already supplies an entry carrying a supported kind, even if the entry is disabled or inert
- **THEN** startup adds no seed for that kind and preserves the existing configuration

#### Scenario: A preferred seed ID is already occupied

- **WHEN** an existing entry of a different kind occupies the preferred seed ID
- **THEN** startup chooses an unused ID deterministically and keeps the occupying entry intact
- **AND** the next identical startup reuses the persisted seed

#### Scenario: Enable a seeded backend

- **WHEN** the operator supplies any required settings and enables the seed with a managed PATCH
- **THEN** the running backend stays disabled
- **AND** after restart the backend follows the ordinary rules for enabled entries

## MODIFIED Requirements

### Requirement: Backends are configured in TOML

The managed file and each explicit TOML source SHALL support `[[backends]]` entries keyed by opaque `id`, with `kind` and kind-specific options. Later layers SHALL override supplied options for that id and preserve other backend entries. A new id SHALL name a kind. Changing the kind for an existing id SHALL use the new kind's defaults and discard previous kind-specific values that the binary recognizes. Unrecognized data SHALL be retained under normal source precedence.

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

#### Scenario: A later file changes the kind of an existing ID

- **WHEN** a later file changes a backend's kind and the earlier entry contains unrecognized data
- **THEN** the known previous kind-specific options are reset and unrecognized values survive unless the later layer supplies a value for the same option
- **AND** runtime eligibility follows the resulting kind and options

### Requirement: Backend kinds are resolved through a registry

A backend registry SHALL map a kind string to a factory that builds the backend from its parameters.
The initial kinds MUST be `stub`, `ollama` and `llamacpp`. An entry with an unregistered kind or with any option unrecognized for its kind SHALL remain inert. Startup SHALL omit it from the runtime registry and backend selection. It SHALL log one warning per offending kind or option per source entry, naming the source, ID and offending identifier with safe formatting and withholding parameter values.

#### Scenario: Known kinds

- **WHEN** the configuration declares backends of kind `stub`, `ollama` and `llamacpp`
- **THEN** all entries are resolved to their respective implementations

#### Scenario: Unknown kind

- **WHEN** the configuration declares a backend with an unregistered kind
- **THEN** startup continues and warns about the kind
- **AND** the backend is absent from runtime listing and cannot be selected

#### Scenario: Known kind with an unrecognized option

- **WHEN** a file supplies an unrecognized option for a known kind, including an option valid only for a different kind
- **THEN** startup warns about that option and preserves the entry in file configuration
- **AND** the backend is absent from runtime listing and cannot be selected

#### Scenario: The default ID has an unsupported entry

- **WHEN** a file makes the default ID inert
- **THEN** the server starts and explicit selections of available backends still work
- **AND** a turn targeting the default ID fails through ordinary backend selection without rerouting

### Requirement: Invalid configuration fails at startup

Malformed TOML, duplicate backend ids within one source, missing or malformed required identity fields, and invalid values for options recognized for the entry SHALL fail startup with a source-aware error and exit code 2. Recognized values SHALL still be checked when unrelated unsupported content makes an entry inert. Unset model inputs for backends that need external data are valid configuration. Those backends SHALL remain configured and report that the required model input is missing on check or selection for generation.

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

#### Scenario: Unknown content accompanies an invalid recognized value

- **WHEN** an entry sets an unrecognized option and supplies a malformed value for a recognized option such as `enabled`
- **THEN** startup fails with a source-aware error naming the recognized option

### Requirement: Reflection backend configuration

The registry SHALL accept the opt-in `reflection` kind through layered TOML and managed configuration. It SHALL accept `api_key` and `api_key_env` as credential sources and resolve a nonblank credential for enabled entries.

#### Scenario: Configure a Reflection backend without a default model

- **WHEN** a TOML entry configures an enabled Reflection backend with a valid credential reference and leaves the model unset
- **THEN** CLI and server startup register the backend by ID and allow model discovery
- **AND** startup makes no Reflection request

#### Scenario: Configure the credential through System

- **WHEN** an authorized client submits a nonblank `api_key` in a managed Reflection backend patch
- **THEN** the managed configuration stores the credential and the backend uses it after restart
- **AND** the credential is masked in every configuration response and audit record

#### Scenario: Use an environment credential

- **WHEN** a Reflection backend has no direct credential and names a nonblank environment variable containing a nonblank value
- **THEN** the backend uses that value without copying it into the managed configuration
- **AND** the variable name remains visible in configuration reads

#### Scenario: Direct credential takes precedence

- **WHEN** an enabled Reflection entry has both a nonblank direct credential and a named environment credential
- **THEN** the backend uses the direct credential

#### Scenario: Fresh installation has no Reflection backend

- **WHEN** the system starts without configured backend entries
- **THEN** regular serve with saving enabled adds a disabled Reflection seed and starts without Reflection credentials
- **AND** startup paths without managed saving add no Reflection seed
- **AND** the offline stub remains the default backend

#### Scenario: Stage a Reflection backend by ID

- **WHEN** an authorized client stages a valid Reflection entry with the current managed revision
- **THEN** the settings appear as pending and apply on restart under the current source precedence rules
- **AND** configuration reads expose the variable name and omit the resolved secret

#### Scenario: Reject missing or invalid credentials and options

- **WHEN** an enabled Reflection entry has neither a direct credential nor a valid environment reference, or has an invalid kind-specific option
- **THEN** startup or the managed write fails through the existing validation path with a safe diagnostic identifying the option

#### Scenario: Skip initialization for a disabled entry

- **WHEN** a syntactically valid Reflection entry is explicitly disabled and its credential is unavailable
- **THEN** it remains visible as disabled and the application starts without initializing a Reflection provider

#### Scenario: Retain disabled backend settings in System

- **WHEN** Reflection is configured with `enabled = false` and a credential or model is configured
- **THEN** System displays the backend and all supported setting names with their configured or unset values
- **AND** it identifies the disabled state separately from the saved settings

### Requirement: OpenRouter is configured by backend ID

The registry SHALL accept the opt-in `openrouter` kind in layered TOML and managed PATCH. Its options SHALL include an optional default model, positive finite connect and read timeouts, per-ID enablement, and credential settings. Startup SHALL make no OpenRouter network requests.

#### Scenario: Start with a legacy or absent managed file

- **WHEN** no active startup layer defines an OpenRouter backend
- **THEN** startup succeeds without credentials
- **AND** regular serve with saving enabled adds a disabled OpenRouter seed without initializing its provider
- **AND** startup paths without managed saving add no OpenRouter seed
- **AND** the existing default backend selection continues to apply

#### Scenario: Start without a default model

- **WHEN** an enabled OpenRouter entry has a usable credential and omits `model`
- **THEN** the CLI and server register its ID and the model catalog remains available

#### Scenario: Start with a disabled entry

- **WHEN** a syntactically valid OpenRouter entry has `enabled = false` and no usable credential
- **THEN** it remains discoverable as disabled and startup skips provider initialization
