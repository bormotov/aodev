# Spec Delta

## ADDED Requirements

### Requirement: System Memory selects stored memory or documentation

When `built-in-documentation` is advertised, System Memory SHALL offer a source selector with `Stored memory` and `Documentation`, defaulting to stored. The documentation source SHALL offer an audience filter of `user`, `developer`, or `all`. Changing the source or audience SHALL reset pagination and apply to list and search. Without the capability, the existing viewer SHALL remain unchanged.

#### Scenario: The default source is stored memory

- **WHEN** the user opens Memory on a server advertising `built-in-documentation`
- **THEN** the source selector shows `Stored memory`
- **AND** the list and search use stored entries only

#### Scenario: The user browses documentation

- **WHEN** the user selects `Documentation`
- **THEN** the list shows built-in chunks from the selected audience
- **AND** the audience filter offers `user`, `developer`, and `all`

#### Scenario: The user searches documentation

- **WHEN** the user submits a nonblank search with the documentation source selected
- **THEN** the results are bounded documentation matches for the selected audience

#### Scenario: The capability is unavailable

- **WHEN** the server does not advertise `built-in-documentation`
- **THEN** the source selector and audience filter are absent
- **AND** the existing stored-memory viewer is unchanged

### Requirement: Documentation entries are read-only in the viewer

Documentation rows SHALL show origin, audiences, document, and heading alongside their timestamps. The detail view SHALL show the full chunk text and metadata and SHALL NOT offer deletion or editing. Documentation chunk counts SHALL be shown separately from stored statistics.

#### Scenario: A documentation row is opened

- **WHEN** the user opens a documentation entry
- **THEN** the viewer shows its full text, audiences, document, heading, and timestamps
- **AND** it offers no delete or edit action

#### Scenario: Stored statistics remain separate

- **WHEN** documentation is available
- **THEN** the viewer shows documentation counts by audience separately from stored entry, deletion, scope, and project counts

### Requirement: Stored-memory controls remain scoped to stored memory

The Include deleted switch and exact-scope filters SHALL apply only to stored memory. The documentation source SHALL ignore them. Switching back to stored memory SHALL restore the stored filters and start again from the first page.

#### Scenario: Stored filters do not affect documentation

- **WHEN** the user selects documentation while an exact-scope filter or Include deleted is active
- **THEN** the documentation list is not restricted by those stored controls
- **AND** the controls indicate that they apply to stored memory

#### Scenario: Returning to stored memory restores its filters

- **WHEN** the user switches from documentation back to stored memory
- **THEN** the stored filter selections are restored
- **AND** the list starts again from the first page
