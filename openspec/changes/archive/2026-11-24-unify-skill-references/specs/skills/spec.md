# Spec Delta

## MODIFIED Requirements

### Requirement: Skill names resolve by locality

The system SHALL compare Skill names case-sensitively after trimming surrounding whitespace. Among definitions selected by attached references and visible in the active context, it SHALL prefer the active project definition, then the active workspace definition, then the global definition. It SHALL return at most one effective definition per name, in the order of the earliest attachment that contributes an eligible match for that name.

#### Scenario: All three layers define the same name

- **WHEN** the global, active workspace, and active project definitions of the name are attached
- **THEN** only the project definition is effective for that name, regardless of reference order

#### Scenario: A local definition is removed

- **WHEN** the winning project definition disappears before the next turn and the workspace and global definitions are attached
- **THEN** the next turn uses the workspace definition if present and otherwise uses the global definition if present

#### Scenario: A local definition is unattached

- **WHEN** only a qualified global reference is attached and the active project has a namesake
- **THEN** the global definition is effective

## ADDED Requirements

### Requirement: Skill attachment paths identify a scope and name

Qualified paths SHALL contain an encoded name and zero, one, or two opaque scope ID segments for global, workspace, and project Skills respectively. Workspace and project segments SHALL identify the eligible context. Paths SHALL be canonical and SHALL exclude host filesystem paths. More than one disk source can provide the same qualified reference within a scope, using the existing live source precedence.

#### Scenario: Labels collide or change

- **WHEN** workspaces have the same display label or a workspace label changes without changing its ID
- **THEN** the distinct IDs give the workspaces distinct paths and relabelling preserves those paths

#### Scenario: A name contains delimiters

- **WHEN** the normalized name contains spaces, Unicode, a slash, or a literal percent sign
- **THEN** canonical segment encoding preserves the name and the slash does not change the scope depth

#### Scenario: Two disk sources provide the same Skill

- **WHEN** two valid files in the same scope define the same name
- **THEN** both remain visible in the catalog with the same reference and the existing live source order chooses the definition

#### Scenario: Historical managed names collide

- **WHEN** multiple existing managed records have the same normalized name
- **THEN** each has a distinct qualified reference and retains its opaque resource ID
