# Spec Delta

## MODIFIED Requirements

### Requirement: Turns are read-only with respect to memory

A turn SHALL write to memory only through an explicit call to an enabled memory mutation tool. Automatic recall and normal turn completion SHALL remain read-only with respect to memory. A lifecycle save pass SHALL run separately from the ordinary turn and SHALL use the same explicit tool-write rule.

#### Scenario: Completed turn stores nothing

- **WHEN** a turn finishes successfully without invoking a memory mutation tool
- **THEN** the ordinary turn writes no memory record

#### Scenario: A tool writes memory

- **WHEN** a turn successfully invokes an enabled memory mutation tool
- **THEN** the change commits through the normal tool execution path
- **AND** a later failure or cancellation of the turn leaves the committed change intact
