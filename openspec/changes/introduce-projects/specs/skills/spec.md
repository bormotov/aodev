# Skills Spec Delta

## MODIFIED Requirements

### Requirement: The regular server discovers configured disk Skills at startup

Before serving requests, the regular server SHALL scan the effective `[workspace].root`, all roots in `[disk_skills].workspace_roots` and `[disk_skills].project_roots`, and eligible directories of stored projects. The optional configuration lists SHALL contain absolute paths and default to empty. Discovery SHALL apply the existing directory trust, containment, file layout and parsing rules to each root.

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

#### Scenario: A stored project supplies a directory

- **WHEN** a stored project has an eligible directory in a known workspace
- **THEN** startup catalogs the discovered Skills with qualified references for that workspace and project
- **AND** a matching configured project root shares the scan and existing qualified references continue to select the same definitions

#### Scenario: Attachment visibility follows the owning workspace

- **WHEN** startup discovers Skills from stored projects in different workspaces
- **THEN** a workspace-bound agent can attach project Skills from its own workspace only
- **AND** a global agent can attach project Skills from all discovered workspaces
