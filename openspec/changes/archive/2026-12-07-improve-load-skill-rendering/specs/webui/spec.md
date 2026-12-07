# Spec Delta

## MODIFIED Requirements

### Requirement: Preview compact tool activity

The WebUI SHALL display readable tool argument previews and non-exec result previews as literal text
in their disclosure labels when suitable. When a tool call carries a server-resolved `label`, the
WebUI SHALL prefer it over an argument-derived preview and SHALL use it for both the call row and
its linked result row. A result row with both a label and a usable first-line preview SHALL show
`<tool>: <label>: <first line>`. Exec results SHALL use the dedicated outcome-and-count summary
instead. Each preview SHALL fit one line, with ellipsis when shortened and the trailing chevron
visible. Expanded rows SHALL expose the full available content.

#### Scenario: A load_skill call names the loaded Skill

- **WHEN** a `load_skill` call carries a server label naming the attached Skill and its result has a first line
- **THEN** the call row reads `load_skill: <skill name>`
- **AND** the result row reads `load_skill: <skill name>: <first line fragment>`
- **AND** expanding either row still shows the complete arguments or result

#### Scenario: A labeled result has no useful first line

- **WHEN** a labeled call's result is empty or contains structured output with no useful plain-text preview
- **THEN** the result row still reads `<tool>: <label>`

#### Scenario: A call has no server label

- **WHEN** a tool call carries no label and has a readable argument or path
- **THEN** the call row keeps the argument-derived preview
- **AND** its result row keeps the existing tool-name prefix

#### Scenario: A search or extraction call has a readable argument

- **WHEN** a call provides a query, URL, URL list, or title and no server label
- **THEN** the call row previews that value

#### Scenario: A call and its result have short values

- **WHEN** a tool call contains a short command or path and a non-exec result is short plain text
- **THEN** the call shows the command or path and the result shows its text in their respective labels
- **AND** expanding either row shows the complete arguments or result respectively

#### Scenario: A result has no useful short preview

- **WHEN** the result is empty or contains structured output that has no useful plain-text preview
- **THEN** the result still has an identifiable row with its full available output on disclosure

## ADDED Requirements

### Requirement: Show disk Skill identifiers in the registry

The Skills page SHALL show each disk Skill's opaque registry identifier at the end of its source row
while keeping the source layout and path visible.

#### Scenario: A package Skill shows its identifier

- **WHEN** the Skills page lists a disk Skill with a package layout
- **THEN** its source row reads `<Package> · <path> (skill_id: <skill_id>)`

#### Scenario: A flat Skill shows its identifier

- **WHEN** the Skills page lists a disk Skill with a flat-file layout
- **THEN** its source row reads `<Flat file> · <path> (skill_id: <skill_id>)`
