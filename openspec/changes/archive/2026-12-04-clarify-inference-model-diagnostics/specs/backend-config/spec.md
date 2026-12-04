# Backend configuration delta

## MODIFIED Requirements

### Requirement: Invalid configuration fails at startup

Malformed TOML, duplicate backend ids within one source, missing or malformed required identity fields, and invalid values for options recognized for the entry SHALL fail startup with a source-aware error and exit code 2. Recognized values SHALL still be checked when unrelated unsupported content makes an entry inert. Unset model inputs SHALL remain valid at startup. Catalog backends SHALL support explicit agent model selection without a backend default. llama.cpp SHALL require a configured model source when checked or used for generation.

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

- **WHEN** Ollama, Reflection or OpenRouter has no default and its other settings are valid, or llama.cpp has neither a model nor a model path
- **THEN** the application can start, list that backend, and run a stub turn without attempting a model download
- **AND** a catalog backend can serve a turn with an explicit model
- **AND** a llama.cpp check identifies the required backend options `model_path` and `model` as alternatives

#### Scenario: Unknown content accompanies an invalid recognized value

- **WHEN** an entry sets an unrecognized option and supplies a malformed value for a recognized option such as `enabled`
- **THEN** startup fails with a source-aware error naming the recognized option
