# Spec Delta

## ADDED Requirements

### Requirement: The API exposes a read-only disk Skill catalog

Implementations providing a disk Skill catalog SHALL advertise `disk-skills` in `getInfo` alongside `skills` and expose authenticated `GET /v1/disk-skills` (`listDiskSkills`). The operation SHALL return `{items, next_cursor}` using the shared limit bounds and cursor semantics, ordered by opaque ID.

#### Scenario: Supported catalog with results

- **WHEN** an authorized client lists the disk catalog
- **THEN** each item contains an opaque ID, name, description, workspace or project origin, an opaque scope ID, a scope label, the source layout, and the source-relative file path
- **AND** if more results exist, the cursor yields the next page without duplicate IDs
- **AND** the response omits server absolute paths, instruction bodies and raw frontmatter

#### Scenario: Empty catalog and older server

- **WHEN** a supporting server has no disk Skill entries
- **THEN** the operation returns an empty page
- **AND** a server without the catalog capability does not expose the operation

#### Scenario: Missing credentials

- **WHEN** authentication is enabled and a request to list disk Skills lacks valid credentials
- **THEN** the response is `401 unauthorized` with the existing bearer challenge

### Requirement: Disk Skill catalog entries are isolated from managed operations

Managed Skill operations and managed attachments SHALL address only managed Skill records. A catalog ID SHALL identify a read-only entry on the disk catalog surface.

#### Scenario: A disk Skill and a managed Skill share a name

- **WHEN** a disk Skill shares its name with a managed Skill
- **THEN** the disk definition appears in the disk catalog and the managed record appears in the managed list

#### Scenario: A catalog ID is sent to a managed operation

- **WHEN** a client submits a disk catalog ID to managed Skill lookup, update, deletion, or managed attachment by ID
- **THEN** the operation returns the existing `404 skill_not_found` response and leaves the disk file and managed state intact
