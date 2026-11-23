# Spec Delta

## ADDED Requirements

### Requirement: Browse disk Skills separately on the Skills screen

When `disk-skills` is advertised, the Skills screen SHALL show a separate Disk Skills section. Each entry SHALL show its name, description when present, scope, source, and a visible Read-only label. The disk section SHALL support loading, retry, an empty state, and loading further pages independently of managed Skills.

#### Scenario: Catalog contains a managed Skill namesake

- **WHEN** the managed list and disk catalog both contain a Skill with the same name
- **THEN** each appears in its respective section
- **AND** disk rows have no edit or delete controls and do not appear in the managed attachment picker
- **AND** the managed row retains its normal actions

#### Scenario: Catalog is empty or fails to load

- **WHEN** the disk catalog is empty or its request fails
- **THEN** the disk section shows the applicable empty state or retry control
- **AND** the managed section remains usable

#### Scenario: Server does not advertise the disk catalog

- **WHEN** the server advertises `skills` without `disk-skills`
- **THEN** the Skills screen shows only the managed section and makes no disk catalog request
