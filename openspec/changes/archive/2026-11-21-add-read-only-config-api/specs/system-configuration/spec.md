# System Configuration Spec Delta

## Purpose

Let API clients inspect effective startup configuration, trace each option to its source, and explain runtime disablement.

## ADDED Requirements

### Requirement: Protected configuration reads

Implementations offering both `GET /v1/system/config` and `GET /v1/system/config/sources` SHALL advertise `system-configuration` in `GET /v1/info`. Both operations SHALL use the existing bearer rules and problem response format.

#### Scenario: Access to the configuration snapshot

- **WHEN** authentication is enabled and a client calls either operation without a valid bearer token
- **THEN** the response is a `401 unauthorized` problem document with `WWW-Authenticate: Bearer`
- **AND** a client with valid credentials receives the configuration response

#### Scenario: Authentication is disabled

- **WHEN** a supporting server starts in its existing unauthenticated mode and a client calls either operation without credentials
- **THEN** the response is successful

### Requirement: Effective options have provenance

The configuration response SHALL include the managed file path and each supported server startup configuration option's resolved value under its configuration-file key path. Each option SHALL identify its winning source as `default`, `managed`, `config:<path>`, `env`, or `cli`. The highest-priority layer that explicitly sets a value SHALL own it even when the value equals an earlier assignment.

#### Scenario: A setting is overridden independently

- **WHEN** multiple layers set `server.port` and the CLI supplies its winning value
- **THEN** the response reports that port with source `cli`
- **AND** an option supplied by an explicit file and untouched by later layers reports `config:<path>` for that file

#### Scenario: Optional values and backend entries

- **WHEN** a supported optional setting is unset and a later explicit file overrides one backend option with an equal value
- **THEN** the unset setting is returned as null with its source
- **AND** the backend option is identifiable by backend ID and its configuration-file key and reports the later file

### Requirement: Startup source order is inspectable

The sources response SHALL report defaults, the managed file, each explicit config file in the order supplied, the configuration environment and the CLI in increasing precedence. Each entry SHALL include its kind, a location when applicable, and whether startup read the file or applied the layer. A missing managed file SHALL appear with its intended path and an unread status.

#### Scenario: Multiple explicit files are read

- **WHEN** the server reads the managed file and two explicit files and receives environment and CLI overrides
- **THEN** the response lists defaults, managed, the two explicit files in the supplied order, environment, and CLI
- **AND** all three file entries have their paths and indicate they were read

#### Scenario: Managed file is first created during startup

- **WHEN** no managed file existed during resolution and the server creates it during startup
- **THEN** the managed file path appears in both responses and the managed source is reported as unread
- **AND** environment and CLI entries indicate whether any overrides from those layers were applied

### Requirement: Secrets are masked before transmission

Both responses SHALL withhold clear-text credentials. Secret option values SHALL appear masked, including recognized secrets in structured values and credential-bearing URLs. Environment variable references SHALL expose only their names. Values that cannot be safely classified or sanitized SHALL be masked.

#### Scenario: Mixed sensitive and public settings

- **WHEN** a backend has credential-bearing URL data, a nested secret value and an API key environment reference
- **THEN** the response masks the credential and nested secret, preserves the environment variable name, and exposes no resolved secret material

### Requirement: Runtime disablement is separate from configured values

The configuration response SHALL attach runtime state and a safe reason to the affected option or component when a startup platform or prerequisite check disables it. Its configured values and their provenance SHALL remain visible subject to redaction.

#### Scenario: Apple backend is unavailable on the startup platform

- **WHEN** the configured Apple Foundation Models backend is disabled by its startup platform check
- **THEN** its runtime state reports the disablement and explains the platform prerequisite
- **AND** its configured values and their sources remain present

### Requirement: Configuration reads use the startup snapshot

Both operations SHALL serve a snapshot captured during startup without re-reading configuration files, re-resolving overrides, or writing configuration. The captured source history and values SHALL remain stable for the lifetime of the process.

#### Scenario: Startup input changes on disk

- **WHEN** a startup file is edited or removed after the server starts
- **THEN** both operations return the same captured configuration and source history as before the change
