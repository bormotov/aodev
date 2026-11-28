# Spec Delta

## ADDED Requirements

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
- **THEN** Reflection is not added to the default backend set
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
