# Spec Delta

## ADDED Requirements

### Requirement: The regular server discovers configured disk Skills at startup

Before serving requests, the regular server SHALL scan the effective `[workspace].root` and all roots in `[disk_skills].workspace_roots` and `[disk_skills].project_roots`. The optional lists SHALL contain absolute paths and default to empty. Discovery SHALL apply the existing directory trust, containment, file layout and parsing rules to each root.

#### Scenario: Effective configuration supplies several roots

- **WHEN** the effective configuration includes a default workspace, additional workspace roots, and project roots
- **THEN** startup checks `.claude/skills`, `.agents/skills`, and `.opencode/skills` in each role and root
- **AND** repeated references to the same canonical root within the same role are scanned once

#### Scenario: Startup has no configured roots

- **WHEN** neither the default workspace nor any catalog roots are configured
- **THEN** the catalog is empty and the server makes no implicit search from the working directory

#### Scenario: Conformance startup

- **WHEN** the Python server starts in conformance mode
- **THEN** it performs no disk Skill catalog scan

### Requirement: Disk Skill startup reports every search location

The regular server SHALL emit one single-line `INFO` summary per startup search location with the root role, absolute root and location, scan outcome, and valid-candidate count. Inaccessible or rejected paths and traversal failures SHALL be reported with a safe outcome and discovery SHALL continue in other locations.

#### Scenario: Populated, empty and absent locations

- **WHEN** startup finds two valid definitions in one source, no valid definitions in an existing second source, and no third source directory
- **THEN** it logs three location summaries with counts of two, zero, and zero and distinct populated, empty, and missing outcomes
- **AND** it emits the existing candidate records without descriptions, instruction bodies, or raw frontmatter

#### Scenario: A source cannot be completely searched

- **WHEN** a source is inaccessible, escapes its trusted root, or traversal fails partway
- **THEN** its summary identifies the unavailable or partial scan outcome and counts any valid definitions actually collected
- **AND** other sources are still checked

### Requirement: Startup discovery supplies a read-only snapshot

The startup catalog SHALL include each valid discovered definition with its origin and source. Definitions that share a name SHALL remain visible as individual entries. The catalog SHALL retain the result of startup discovery until restart. Turn resolution SHALL continue to read live definitions using only the active scope and managed fallback.

#### Scenario: An inactive or shadowed definition is discovered

- **WHEN** two definitions share a name across sources or roots
- **THEN** the startup catalog lists both
- **AND** an attached name in a turn resolves using the existing source and scope precedence

#### Scenario: A disk file changes between turns

- **WHEN** a Skill in the active context is edited or removed after startup
- **THEN** the next turn uses the live definition or the existing fallback
- **AND** the startup catalog retains the original scan result until the server restarts
