# Agent change plans spec delta

## ADDED Requirements

### Requirement: Proposed directory paths follow destination filesystem rules

`submit_change_plan` SHALL apply the filesystem naming and applicable path limits to supplied workspace and project `directory` values. A violation SHALL identify the affected item, field and naming reason through the existing field diagnostics and prevent submission. Application SHALL recheck names using the resolved destination and report naming failures through the existing item outcome.

#### Scenario: An invalid directory name is proposed

- **WHEN** an otherwise valid plan contains an invalid or overlong directory component in a workspace or project item
- **THEN** the tool returns a filename, directory-name or path-length diagnostic for that item's `directory` field
- **AND** the plan does not enter pending review

#### Scenario: Destination limits differ at application time

- **WHEN** an approved plan's directory name no longer meets the destination filesystem rules at application time
- **THEN** the affected item reports the directory naming failure through its outcome
- **AND** the invalid directory is not created
