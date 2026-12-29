# Spec Delta

## MODIFIED Requirements

### Requirement: Enabling verifies the installed OpenSpec CLI

Enabling SHALL verify the OpenSpec CLI in the project's directory against the stable 2.5.x release line (reported range `>=2.5.0 <2.6.0`). A successful check SHALL enable the project. A failed check SHALL leave it disabled and report the outcome without host paths: a missing or unreadable CLI as `openspec_cli_unavailable`, and a version outside the range as `openspec_version_unsupported` with the reported version and the supported range.

#### Scenario: Supported version

- **WHEN** the CLI reports a version inside the supported range
- **THEN** the project is enabled and reads report the checked version and the supported range

#### Scenario: Unsupported version

- **WHEN** the CLI reports a version outside the supported range
- **THEN** the project stays disabled and the response carries `openspec_version_unsupported` with the reported version and the supported range

#### Scenario: CLI missing or unreadable

- **WHEN** the CLI cannot be launched or its version cannot be determined
- **THEN** the project stays disabled and the response carries `openspec_cli_unavailable`

#### Scenario: Patch releases and build metadata

- **WHEN** the CLI reports `2.5.0`, `2.5.12` or `2.5.12+local.1` for an otherwise eligible project
- **THEN** enabling succeeds and state reports the original version and `>=2.5.0 <2.6.0`

#### Scenario: Earlier releases, future releases and prereleases

- **WHEN** the CLI reports `1.16.1`, `2.4.9`, `2.6.0`, `3.0.0` or `2.5.1-rc.1`
- **THEN** enabling returns `409 openspec_version_unsupported` with the reported version and `>=2.5.0 <2.6.0`

### Requirement: Tasks are checkbox list items

A task SHALL be a Markdown list item that carries a checkbox. After trimming whitespace inside the checkbox, only `x` or `X` SHALL mark a task complete; any other marker SHALL count as incomplete. A list item without a checkbox SHALL NOT count as a task, and a nested task item SHALL count like its parent.

#### Scenario: A list item without a checkbox

- **WHEN** a tasks file holds three checkbox items and one plain list item
- **THEN** the change reports three tasks

#### Scenario: Unfamiliar marker

- **WHEN** a tasks file holds one item marked `[x]` and one marked `[~]`
- **THEN** the change reports two tasks with one complete

#### Scenario: Empty and padded markers

- **WHEN** a tasks file contains list items marked `[]`, `[ x]`, and `[ X ]`
- **THEN** the change reports three tasks with two complete
