# Spec Delta

## ADDED Requirements

### Requirement: Agent forms filter Skill options by source

Where the Agent create or edit form offers Skill attachments, it SHALL show compact, keyboard-operable controls above the list in this order: All, Built-in, System, Workspace, Project. The four source controls SHALL expose independent selected states. The form SHALL show every eligible option by default. All SHALL clear the source selections, and an empty selection SHALL show every eligible option.

#### Scenario: Filter by origin across all eligible scopes

- **GIVEN** the picker offers built-in, managed global, workspace, and project Skills
- **WHEN** the user enables a source filter
- **THEN** Built-in matches application-bundled Skills, System matches managed global Skills, Workspace matches workspace-origin Skills from every workspace already eligible in the form, and Project matches project-origin Skills from every project already eligible in the form
- **AND** Skills with the same name match according to their individual origins

#### Scenario: Combine and reset filters

- **WHEN** the user enables Workspace and Project
- **THEN** the list shows the union of the eligible workspace and project options
- **WHEN** the user presses All or turns off the last active source filter
- **THEN** all eligible options are visible and all four source filters are off

#### Scenario: Filtering preserves the attachment draft

- **WHEN** a filter hides an already selected Skill and the user selects another Skill and saves
- **THEN** the hidden Skill remains selected and is submitted in its original position alongside the newly selected Skill
- **AND** revisiting its source or pressing All before saving shows the retained selection

#### Scenario: An unavailable attachment has no known origin

- **WHEN** a saved attachment has no available source metadata
- **THEN** All shows the attachment with its existing fallback label and removal behavior
- **AND** filtering preserves the saved reference until the user explicitly removes it

#### Scenario: A matching Skill is on a later page

- **WHEN** a source is selected and more pages from a catalog supplying that source are available
- **THEN** the user can load further pages with the filter still active, even if no currently loaded option matches
- **AND** newly loaded options are filtered by the same selection

#### Scenario: Change only the source filters while editing

- **WHEN** a user changes source filters and saves an unrelated agent setting
- **THEN** the edit omits attachment fields
- **AND** reopening the form starts with All
