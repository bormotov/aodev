# skill-context Specification

## Purpose

Defines which workspace and project directories supply Skills in a session.

## Requirements

### Requirement: A project can supply an optional Skill directory

A session's Skill context SHALL identify its workspace and derive its project from its stored project reference. A project SHALL remain valid without a directory. Configured built-in sources SHALL be eligible in every session. Workspace and project disk Skill candidates SHALL come from the active workspace and the session's project. Project selection MUST NOT be inferred from process or tool working directories, agent metadata, or catalog roots.

#### Scenario: A project has no directory

- **WHEN** a session belongs to a project without a directory
- **THEN** its Skill resolution uses the workspace, global, and built-in layers

#### Scenario: The session has no workspace

- **WHEN** a session has no workspace context
- **THEN** its Skill resolution uses the global and built-in layers

#### Scenario: A sibling project has the same Skill

- **WHEN** a different project in the active workspace defines an attached Skill name
- **THEN** that project's directory does not supply candidates to the session

#### Scenario: A projectless session runs in a workspace with projects

- **WHEN** a session has no project and its workspace has projects with matching Skills
- **THEN** the session resolves Skills from the workspace, global, and built-in layers

#### Scenario: A recorded directory becomes unavailable

- **WHEN** the session's project directory is missing, inaccessible, or outside its owning workspace after path resolution
- **THEN** the project association is retained and the turn uses the available eligible workspace, global, and built-in definitions

#### Scenario: Two sessions share an agent

- **WHEN** two sessions of different projects use one agent with an attachment that selects a definition in each project
- **THEN** each session can resolve only its own project's definition

### Requirement: Disk Skill discovery uses the directory trust policy

Every built-in, workspace, or project Skill directory SHALL pass through a single trust policy before discovery. The initial policy SHALL treat eligible directories in those roles as trusted.

#### Scenario: A project supplies a Skill

- **WHEN** a session enters a project with a Skill directory
- **THEN** the initial trust policy permits discovery from that directory

#### Scenario: Application sources pass through discovery checks

- **WHEN** discovery reads a configured built-in directory
- **THEN** it applies the same directory trust, containment, and file checks as other disk sources
