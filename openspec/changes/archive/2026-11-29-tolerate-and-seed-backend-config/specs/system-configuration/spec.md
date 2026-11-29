# Spec Delta

## MODIFIED Requirements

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

### Requirement: GET reports pending managed values

GET SHALL add `pending_value` for each supported stored value that differs from its running effective value. An option removed from the managed file since startup SHALL use `pending_value: null` if removal changes the managed contribution relative to the running value. An option with no pending change SHALL omit the field.

#### Scenario: Pending state is visible without applying it

- **WHEN** PATCH changes a managed option, changes a secret to a different value, removes a setting whose fallback differs, or stages an option absent from the running configuration
- **THEN** GET reports each staged value, masks secrets, and represents the removed value with explicit null
- **AND** running values and their provenance continue to describe the startup configuration

#### Scenario: Unknown data is present in the current revision

- **WHEN** a managed revision contains unknown sections, options or unsupported entries
- **THEN** GET can return its current ETag without adding pending rows for that data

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
