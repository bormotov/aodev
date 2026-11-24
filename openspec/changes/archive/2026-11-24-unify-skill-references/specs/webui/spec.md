# Spec Delta

## MODIFIED Requirements

### Requirement: Agent forms manage Skill attachments

On servers advertising skills, Agent create/edit forms SHALL offer labelled multiple selection with Skill names and descriptions and access to all list pages. With `skill-references`, the selection SHALL use qualified references from the managed list and supported disk catalog, show scope for namesakes, and submit `skill_refs`. With only the legacy capability, it SHALL use managed IDs and `skill_ids`. Selections SHALL initialize from saved attachments and preserve retained order across pagination and retries. Editing SHALL send attachments only when the selection changes.

#### Scenario: Select across pages
- **WHEN** a user selects managed and disk Skills from different pages on a qualified server and saves a new agent
- **THEN** every selected reference is submitted once in selection order

#### Scenario: Detach all
- **WHEN** a user clears all existing attachments and saves an active agent
- **THEN** the patch sends an empty attachment array in the field supported by the server

#### Scenario: Preserve attachments during unrelated edits
- **WHEN** a user edits other agent settings while Skill pages are loading, unavailable, or only partly loaded
- **THEN** the patch omits attachment fields and existing attachments remain intact

#### Scenario: A selected Skill disappears
- **WHEN** refresh or saving reports that a selected Skill is missing
- **THEN** the form retains the selection and other draft values, shows the failure, and supports refresh and explicit removal of the unavailable reference

#### Scenario: Archived agents
- **WHEN** an archived agent appears in Agents
- **THEN** its existing read-only behavior applies to Skill attachments as well

#### Scenario: Select among same-name definitions
- **WHEN** an eligible managed, workspace, and project definition share a name
- **THEN** the picker labels their scopes and permits selecting their distinct paths

### Requirement: Browse disk Skills separately on the Skills screen

When `disk-skills` is advertised, the Skills screen SHALL show a separate Disk Skills section. Each entry SHALL show its name, description when present, scope, source, and a visible Read-only label. The disk section SHALL support loading, retry, an empty state, and loading further pages independently of managed Skills.

#### Scenario: Catalog contains a managed Skill namesake

- **WHEN** the managed list and disk catalog both contain a Skill with the same name
- **THEN** each appears in its respective section
- **AND** disk rows have no edit or delete controls and can be selected as attachments when the server provides an eligible qualified reference
- **AND** the managed row retains its normal actions

#### Scenario: Catalog is empty or fails to load

- **WHEN** the disk catalog is empty or its request fails
- **THEN** the disk section shows the applicable empty state or retry control
- **AND** the managed section remains usable

#### Scenario: Server does not advertise the disk catalog

- **WHEN** the server advertises `skills` without `disk-skills`
- **THEN** the Skills screen shows only the managed section and makes no disk catalog request
