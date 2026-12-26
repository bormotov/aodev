# Spec Delta

## ADDED Requirements

### Requirement: Stable chat composer layout
The WebUI SHALL align composer actions with the top of the message field and separate the field border from the first action by 0.75rem horizontally. At a fixed available width, a single-agent turn SHALL preserve field width and spacing and replace primary Send with an equally sized Stop in the same position relative to the field.

#### Scenario: Expand the draft
- **WHEN** the user adds lines, pastes multiline text or resizes the field vertically
- **THEN** the top edges of primary Send and any branch button align with the field's top border
- **AND** both retain their one-line button dimensions and the field focus outline remains clear of the buttons

#### Scenario: Wait with branching available
- **WHEN** a single-agent composer switches from two send actions to an active turn
- **THEN** only Stop appears in the action row, matching the primary Send button's width, height and offsets from the field
- **AND** the field width and horizontal gap are unchanged and the former branch position is empty and cannot receive focus
- **AND** when the turn ends both send actions return without shifting the field horizontally

#### Scenario: Wait without branching
- **WHEN** a single-agent composer with only Send switches to Stop
- **THEN** the field keeps its width and gap and Stop occupies the sole Send position without reserving a branch slot

### Requirement: Composer action icons and titles
The WebUI SHALL render Send, Send in new branch, Stop and Stop all as icon buttons, each with a matching accessible name and a text title. Stop SHALL use a filled square and Stop all SHALL use two offset squares.

#### Scenario: Stop a group turn
- **WHEN** a group turn offers Stop and Stop all
- **THEN** both actions appear as equal square icon buttons with distinct icons and the titles “Stop” and “Stop all”
