# Spec Delta

## MODIFIED Requirements

### Requirement: System organizes configuration into tabs

The System page SHALL show System, Server, Workspace and Backends tabs in that order, followed by a tab for each additional top-level configuration section present in the snapshot. System SHALL be the default tab and show the runtime overview with read-only running settings. Each additional configuration tab SHALL start with a short description maintained in the WebUI and use the existing option rows and edit dialog. The Memory tab SHALL also appear when the server advertises `memory` independently of the configuration snapshot.

#### Scenario: Browse an additional section

- **WHEN** the configuration snapshot includes logging, storage, and disk_skills options
- **THEN** Logging, Storage, and Disk_skills appear after Backends
- **AND** selecting each tab shows its description and configuration rows
- **AND** supported options remain manageable through existing controls

#### Scenario: Use tabs with a keyboard

- **WHEN** the user navigates and activates a tab using the keyboard
- **THEN** the selected tab and its panel are identifiable to assistive technology and focus remains visible

#### Scenario: Capabilities vary by deployment

- **WHEN** the server advertises Memory without configuration support
- **THEN** the Memory tab shows the supported statistics and viewer
- **AND** when only the Memory configuration section is present, the tab shows the settings without making Memory API requests

## ADDED Requirements

### Requirement: System Memory shows the running store and its statistics

Memory SHALL show the running storage location and size together and use the existing configuration controls for a supported path option. It SHALL show total and deleted entry counts, counts for every scope and by project ID, and last write time. It SHALL identify unavailable values and distinguish loading, errors, and an empty store. System Refresh SHALL reload Memory data while preserving the active tab and filters.

#### Scenario: Location change is pending

- **WHEN** a user stages a new path while the server still uses the old database
- **THEN** the configuration row shows the pending value and restart state
- **AND** size and statistics continue to describe the running store

#### Scenario: The store has zero entries

- **WHEN** statistics report zero entries and a null last write time
- **THEN** the tab shows the reported zero counts, an empty project breakdown, and that no write has occurred

### Requirement: System Memory supports browsing and full-text search

Memory SHALL list entries across the permitted store with opaque pagination and show each row's scope, binding ID when present, and creation, update, and applicable deletion timestamps. It SHALL offer plain-text search and an Include deleted switch, off by default. With `memory-scope-filter`, it SHALL offer a scope kind and opaque binding ID filter that applies to list and search. Otherwise it SHALL indicate that exact filters are unavailable.

#### Scenario: Browse, filter, and search

- **WHEN** the user selects a workspace, project, agent, or user binding
- **THEN** the list starts again from the first page and shows only entries matching that kind and ID, subject to the deletion setting
- **AND** submitting a nonblank search uses the same filter and deletion setting and shows bounded, ranked results without a load-more control
- **AND** clearing the search returns to the first list page with the current filters

#### Scenario: Read failure

- **WHEN** statistics, list, search, or entry details fail to load
- **THEN** the UI shows an error and allows retry while any independently available Memory content remains usable

### Requirement: System Memory shows entry details and allows soft deletion

Opening a row SHALL display its full text and structured metadata as inert text, along with scope, timestamps, and available source IDs. Mark as deleted SHALL be the sole entry mutation exposed in the viewer and SHALL require confirmation for a live entry. After success the viewer SHALL refresh the current results and statistics. Deleted entries SHALL remain inspectable when included.

#### Scenario: Mark a live entry as deleted

- **WHEN** the user confirms deletion and the API succeeds
- **THEN** the entry is removed from default results and remains visible with its deletion time when Include deleted is on
- **AND** refreshed statistics reflect the delete and the viewer offers no further mutation for the deleted entry

#### Scenario: Deletion fails or is cancelled

- **WHEN** deletion is rejected or cancelled
- **THEN** the viewer retains the entry
- **AND** on failure it reports the error without portraying the entry as deleted
