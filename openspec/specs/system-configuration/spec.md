# system-configuration Specification

## Purpose

Let API clients inspect effective startup configuration, trace each option to its source, and explain runtime disablement.

## Requirements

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

#### Scenario: Unknown configuration never creates an option row

- **WHEN** a file includes an unknown section, an unknown key in a supported section, or an unsupported backend entry
- **THEN** the response omits those sections, keys and entries
- **AND** supported options still report their winning sources and supported unset values remain visible

#### Scenario: Startup inserts a disabled backend

- **WHEN** regular serve saves a seed for a previously unrepresented kind
- **THEN** the seed appears in that process's startup snapshot with enabled set to false and a disabled runtime state
- **AND** on a later restart that reads the saved seed, the stored settings report the managed source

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

Configuration read and write responses SHALL withhold clear-text credentials. Secret option values SHALL appear masked, including recognized secrets in structured values and credential-bearing URLs. Environment variable references SHALL expose only their names. Values that cannot be safely classified or sanitized SHALL be masked. Error responses SHALL identify invalid options without exposing sensitive inputs.

#### Scenario: Mixed sensitive and public settings

- **WHEN** a backend has credential-bearing URL data, a nested secret value and an API key environment reference
- **THEN** the response masks the credential and nested secret, preserves the environment variable name, and exposes no resolved secret material

#### Scenario: A credential-bearing option is edited

- **WHEN** a client sets a valid configuration option that contains a credential
- **THEN** the managed file stores the submitted value and PATCH and GET mask it
- **AND** if validation rejects a sensitive input, the error identifies the option without echoing the credential

### Requirement: Runtime disablement is separate from configured values

The configuration response SHALL attach runtime state and a safe reason to the affected option or component when its startup configuration or a startup platform or prerequisite check disables it. Its configured values and their provenance SHALL remain visible subject to redaction.

#### Scenario: Apple backend is unavailable on the startup platform

- **WHEN** the configured Apple Foundation Models backend is disabled by its startup platform check
- **THEN** its runtime state reports the disablement and explains the platform prerequisite
- **AND** its configured values and their sources remain present

#### Scenario: A backend is disabled through its setting

- **WHEN** the backend starts with an effective `enabled = false`
- **THEN** its runtime state is `disabled` and the reason identifies configuration as the cause
- **AND** the configured value remains visible as `false` with its winning source

### Requirement: Configuration reads use the startup snapshot

Effective values, provenance, runtime state, and source history SHALL come from the startup snapshot for the process lifetime. When managed write support is available, `GET /v1/system/config` SHALL also read the current managed revision and pending values. Configuration reads SHALL never write configuration or re-resolve the startup layers.

#### Scenario: Startup input changes on disk

- **WHEN** a startup file is edited or removed after the server starts
- **THEN** both GET operations return the same captured effective configuration and source history as before the change
- **AND** only a change to the managed file can affect the managed revision or pending values

### Requirement: Managed configuration writes use existing access rules

Implementations exposing `PATCH /v1/system/config` SHALL advertise `system-configuration-write` in `GET /v1/info` alongside `system-configuration`. PATCH SHALL use the existing bearer rules and problem format.

#### Scenario: Authentication is required

- **WHEN** authentication is enabled and a client issues PATCH without a valid bearer token
- **THEN** PATCH returns a `401 unauthorized` problem with `WWW-Authenticate: Bearer`

#### Scenario: The managed file is read-only for this run

- **WHEN** an authorized client issues PATCH against a supporting server started with `--config-no-save`
- **THEN** PATCH returns a `403 config_read_only` problem identifying the startup policy
- **AND** neither the managed file nor its backups change

### Requirement: Patches update managed options atomically

PATCH SHALL accept a partial JSON configuration with the same keys and nesting as a config file. Omitted options retain their stored value. A supplied value sets an option and JSON `null` removes it from the managed layer. The resulting settings resolve on restart in the existing source order. PATCH SHALL modify only the managed file and its backups.

#### Scenario: Update and remove options in one request

- **WHEN** a patch supplies a server option and sets another to null
- **THEN** the managed file sets the first option and omits the second
- **AND** the running settings and the explicit files remain unchanged
- **AND** the removed option falls back to the built-in default on restart unless a higher-priority layer supplies it

#### Scenario: Patch one backend by ID

- **WHEN** a patch supplies a backend array entry with an existing ID and a subset of its options
- **THEN** the patch changes only the affected entry and preserves unrelated options and other entries
- **AND** a normal backend kind change follows the configuration loader's kind-specific rules

### Requirement: Managed backend enablement is visible and writable

GET SHALL include a boolean startup option with `key: ["enabled"]`, its `backend_id`, and its winning source for every supported configured backend. PATCH SHALL accept a boolean or a managed removal specified as `null` for that option by ID and SHALL use the existing managed revision, validation, precedence and restart rules.

#### Scenario: A configured-enabled backend fails a prerequisite

- **WHEN** startup resolves `enabled = true` and disables the backend because a prerequisite is missing
- **THEN** GET returns `true` for the option and a separate runtime disabled state with the prerequisite reason

#### Scenario: Stage a per-backend toggle

- **WHEN** an authorized client sends a valid strong revision and `{"backends":[{"id":"stub","enabled":false}]}` for an enabled backend
- **THEN** PATCH stages `false` for that ID and reports that restart is required
- **AND** subsequent GET reports the startup value `true` with `pending_value: false`
- **AND** after restart GET reports `false` as the startup value if no later source overrides it

#### Scenario: Stage enablement for a disabled backend

- **WHEN** an authorized client patches `enabled: true` for a configured-disabled backend
- **THEN** PATCH stages `true` using the same revision and precedence rules
- **AND** the running disablement reason remains visible until restart

#### Scenario: Reset the managed setting

- **WHEN** PATCH supplies `enabled: null` for an ID with a stored setting
- **THEN** the managed layer removes the setting
- **AND** the next startup uses the default `true` or the winning value from a later source

#### Scenario: An invalid value is rejected atomically

- **WHEN** PATCH supplies a string or number for `enabled`
- **THEN** the server returns `400 validation_error` identifying the option and preserves the managed file and revision

### Requirement: Patches use configuration-file validation

The server SHALL validate known options using the startup rules. PATCH SHALL reject unknown keys, unsupported kinds, parameters unsupported by the entry's kind, and invalid values even when an override masks them. Validation failures SHALL return a `400 validation_error` problem naming the offending option and leave the managed file and its backups untouched.

#### Scenario: One invalid field rejects a mixed patch

- **WHEN** a patch contains a valid palette change and an invalid port or unknown option
- **THEN** the response identifies the offending key
- **AND** neither option is written

#### Scenario: Removal would leave an invalid configuration

- **WHEN** a patch would leave a managed backend without a required setting and no valid fallback supplies it
- **THEN** the server identifies the missing setting and rejects the patch

#### Scenario: Unsupported fields are submitted through PATCH

- **WHEN** a client supplies an unknown backend kind or an unknown option, including an unknown option set to null
- **THEN** PATCH returns `400 validation_error` and leaves the managed file, revision and backups untouched

### Requirement: Managed writes preserve unknown startup options

The managed store SHALL preserve unknown sections and options and unsupported backend entries during unrelated writes. PATCH SHALL reject edits targeting an unsupported backend entry with `400 validation_error`. Responses SHALL omit unsupported content, and logs SHALL withhold its values.

#### Scenario: An existing managed file has an unrecognized option

- **WHEN** the managed file contains an unrecognized option and PATCH changes a recognized option
- **THEN** the write preserves the unrecognized option in the file
- **AND** configuration responses omit it and logs omit its value

#### Scenario: An existing managed file has unsupported backend entries

- **WHEN** the managed file contains entries with an unsupported kind or unsupported options and PATCH changes an unrelated supported setting
- **THEN** the write succeeds and preserves those entries and their values
- **AND** their values do not appear in the response or audit log

#### Scenario: A PATCH targets an unsupported backend ID

- **WHEN** a patch attempts to replace, enable, update or remove an unsupported entry
- **THEN** the entire patch is rejected and the managed file, revision and backups are unchanged

### Requirement: Writes require the current managed revision

On supporting servers GET SHALL return an opaque strong ETag for the current managed revision. PATCH SHALL require that tag in `If-Match` and return the resulting revision in the success response. The revision comparison and publication SHALL be serialized with other managed writes.

#### Scenario: Clients submit the same revision

- **WHEN** two clients obtain the same revision and one commits a change first
- **THEN** the second receives a `412 config_conflict` problem and makes no changes
- **AND** GET returns the new revision for a refreshed request

#### Scenario: The managed file was edited outside the API

- **WHEN** the managed file changes on disk after a client obtains its ETag and before the write is checked
- **THEN** PATCH rejects the stale tag with `412 config_conflict`

#### Scenario: The precondition is missing

- **WHEN** an authorized client issues PATCH to a writable server without `If-Match`
- **THEN** PATCH returns a `428 config_precondition_required` problem and makes no changes

### Requirement: PATCH uses managed configuration persistence

A changed patch SHALL publish the managed file atomically, back up any previous version and retain the most recent ten backups. A no-op SHALL preserve the managed file, its ETag and the backup set. Failure before publication SHALL leave the managed file intact.

#### Scenario: A patch makes no stored changes

- **WHEN** a valid patch repeats the stored values or removes only absent options
- **THEN** PATCH returns success with an empty changes list and the same ETag
- **AND** it performs no managed file write or backup

#### Scenario: A write exceeds backup retention

- **WHEN** a patch changes an existing managed file with ten retained versions
- **THEN** the immediately prior file is backed up and the oldest version is removed

### Requirement: PATCH reports stored values and current overrides

For every changed option the success response SHALL report the key path, backend ID where applicable, stored value or null for removal, the running effective value or null if absent, and `restart_required: true`. It SHALL include `overridden_by` when the running option's winning source is an explicit file, environment or CLI.

#### Scenario: An explicit source overrides a stored edit

- **WHEN** a server uses `server.port` from an explicit file and a patch stores a different port
- **THEN** the response reports the new stored port, the port still in use, `overridden_by` with that file's source, and `restart_required: true`
- **AND** restarting with the same file uses its port and can persist that file value back into the managed file during startup

### Requirement: GET reports pending managed values

GET SHALL add `pending_value` for each supported stored value that differs from its running effective value. An option removed from the managed file since startup SHALL use `pending_value: null` if removal changes the managed contribution relative to the running value. An option with no pending change SHALL omit the field.

#### Scenario: Pending state is visible without applying it

- **WHEN** PATCH changes a managed option, changes a secret to a different value, removes a setting whose fallback differs, or stages an option absent from the running configuration
- **THEN** GET reports each staged value, masks secrets, and represents the removed value with explicit null
- **AND** running values and their provenance continue to describe the startup configuration

#### Scenario: Unknown data is present in the current revision

- **WHEN** a managed revision contains unknown sections, options or unsupported entries
- **THEN** GET can return its current ETag without adding pending rows for that data

### Requirement: Memory database location is a managed startup option

Regular Python servers SHALL expose `["memory", "path"]` in the effective configuration snapshot with its winning source. The default SHALL be `memory.db` in the resolved data directory. Managed PATCH SHALL accept `memory.path` as an absolute filesystem path or null for removal and apply the existing revision, validation, precedence, backup, pending-value, and restart rules. `AODEV_MEMORY_PATH` SHALL override file layers.

#### Scenario: Stage a different location

- **WHEN** the client saves a valid memory path with the current managed revision
- **THEN** the configuration API reports the stored change and running location according to the existing pending and override rules
- **AND** the running store keeps serving the same entries from the same file until restart

#### Scenario: Return to the default

- **WHEN** the user removes the managed path and the server restarts without another source specifying it
- **THEN** the service uses `memory.db` in the resolved data directory

#### Scenario: Reject an invalid path

- **WHEN** a client supplies an empty or relative path, a path with an embedded NUL, a directory, or a path that aliases the effective session database
- **THEN** PATCH returns `400 validation_error` for `memory.path` and leaves the managed file and backups intact
- **AND** a regular runtime fails startup if its effective configuration has such a path

### Requirement: The memory digest budget is a managed startup option

Regular Python runtimes SHALL accept `memory.digest_budget_bytes` as a nonnegative integer, defaulting to 2048 bytes. `AODEV_MEMORY_DIGEST_BUDGET_BYTES` SHALL override file layers. The server SHALL expose the effective value and its source. Managed PATCH SHALL accept the same values or null for removal and follow existing revision, pending-value, and restart rules.

#### Scenario: Stage a disabled digest

- **WHEN** a client stages a budget of zero with the current managed revision
- **THEN** the running server reports the pending value through the existing configuration interface
- **AND** zero disables the digest after restart if it is the effective value

#### Scenario: Environment precedence and removal

- **WHEN** an environment value overrides a file value
- **THEN** the effective configuration reports the environment value and source
- **AND** removing the managed value preserves the normal precedence of other layers

#### Scenario: Reject invalid budgets

- **WHEN** a negative, fractional, or boolean budget is supplied in a startup file or managed PATCH
- **THEN** startup fails validation or PATCH returns `400 validation_error`, respectively
- **AND** a rejected PATCH leaves the managed file and its backups intact

### Requirement: Stream repetition thresholds are configurable startup options

Regular Python servers SHALL expose `repetition_detection.min_fragment_length` and `repetition_detection.repeat_count` with their winning sources. Defaults SHALL be 128 Unicode code points and 8 consecutive copies. Valid integer ranges SHALL be 1 through 4096 and 2 through 32, respectively. The detector SHALL support repeating units up to 4096 code points.

#### Scenario: File and environment values use normal precedence
- **WHEN** the same threshold is set in a managed or explicit TOML file and by its corresponding `AODEV_REPETITION_DETECTION_MIN_FRAGMENT_LENGTH` or `AODEV_REPETITION_DETECTION_REPEAT_COUNT` environment variable
- **THEN** the effective startup value and its source reflect the environment override
- **AND** the shared CLI harness resolves those options through the same configuration layers

#### Scenario: Managed changes take effect at restart
- **WHEN** an authenticated client stages a valid threshold or uses null to remove the managed override with the current revision
- **THEN** system configuration reports the pending change under the existing rules and the running process keeps its startup value
- **AND** after restart the harness uses the new effective value under normal precedence

#### Scenario: Invalid thresholds are rejected
- **WHEN** a supplied threshold is a boolean, non-integer, or outside its allowed range
- **THEN** startup rejects the invalid configuration or managed PATCH rejects the write atomically, as applicable

### Requirement: Managed backend entries can be created and removed as units

A PATCH backend array entry whose id is new to the managed layer SHALL create a managed entry that names its kind; the entry resolves with that kind's defaults and applies after restart like other managed values. Removing every managed option of a supported entry with null SHALL remove the entry from the managed layer. A patch that removes nothing SHALL remain a no-op under the existing revision rules.

#### Scenario: Create a backend entry

- **WHEN** a patch supplies an unused id with a kind and optional settings
- **THEN** the managed layer gains one entry for that id
- **AND** the success response reports the staged options and `restart_required`
- **AND** after restart the backend appears in the running backend list

#### Scenario: Remove a managed-only backend entry

- **WHEN** a patch nulls every managed option of an entry that only the managed layer supplies
- **THEN** the entry is removed from the managed layer
- **AND** after restart the removed managed settings no longer contribute to the running configuration
- **AND** if the kind is now unrepresented and startup saves the managed file, startup inserts a disabled seed with defaults

#### Scenario: Removal falls back to other sources

- **WHEN** a patch nulls every managed option of an entry that built-in defaults or an explicit configuration file also supply
- **THEN** the managed options are removed
- **AND** after restart the backend remains configured from those sources

#### Scenario: Removing nothing is a no-op

- **WHEN** a patch nulls options for an id with no managed contribution
- **THEN** the managed file, its backups and the revision are unchanged
- **AND** the response reports no changes
