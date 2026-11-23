# skill-context Specification

## Purpose

Defines which workspace and project directories supply Skills in a session.

## Requirements

### Requirement: A project can supply an optional Skill directory

A session's Skill context SHALL identify its workspace and, when associated with one, its project in that workspace. A project SHALL remain valid without a directory. Only the active workspace and active project SHALL supply disk Skills to resolution.

#### Scenario: A project has no directory

- **WHEN** a session belongs to a project without a directory
- **THEN** its Skill resolution uses the workspace and global layers

#### Scenario: The session has no workspace

- **WHEN** a session has no workspace context
- **THEN** its Skill resolution uses the global layer alone

#### Scenario: A sibling project has the same Skill

- **WHEN** a different project in the active workspace defines an attached Skill name
- **THEN** that project's directory does not supply candidates to the session

### Requirement: Disk Skill discovery uses the directory trust policy

Every workspace or project Skill directory SHALL pass through a single trust policy before discovery. The initial policy SHALL treat all eligible workspace and project directories as trusted.

#### Scenario: A project supplies a Skill

- **WHEN** a session enters a project with a Skill directory
- **THEN** the initial trust policy permits discovery from that directory
