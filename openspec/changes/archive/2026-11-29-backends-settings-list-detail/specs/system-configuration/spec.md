# Spec Delta

## ADDED Requirements

### Requirement: Managed backend entries can be created and removed as units

A PATCH backend array entry whose id is new to the managed layer SHALL create a managed entry that names its kind; the entry resolves with that kind's defaults and applies after restart like other managed values. Removing every managed option of an entry with null SHALL remove the entry from the managed layer. A patch that removes nothing SHALL remain a no-op under the existing revision rules.

#### Scenario: Create a backend entry

- **WHEN** a patch supplies an unused id with a kind and optional settings
- **THEN** the managed layer gains one entry for that id
- **AND** the success response reports the staged options and `restart_required`
- **AND** after restart the backend appears in the running backend list

#### Scenario: Remove a managed-only backend entry

- **WHEN** a patch nulls every managed option of an entry that only the managed layer supplies
- **THEN** the entry is removed from the managed layer
- **AND** after restart the backend is absent from the running configuration

#### Scenario: Removal falls back to other sources

- **WHEN** a patch nulls every managed option of an entry that built-in defaults or an explicit configuration file also supply
- **THEN** the managed options are removed
- **AND** after restart the backend remains configured from those sources

#### Scenario: Removing nothing is a no-op

- **WHEN** a patch nulls options for an id with no managed contribution
- **THEN** the managed file, its backups and the revision are unchanged
- **AND** the response reports no changes
