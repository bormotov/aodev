# Spec Delta

## ADDED Requirements

### Requirement: Tool calls may expose a harness-resolved display label

A resolved tool MAY supply a synchronous display label for a call. When one is supplied, the loop
SHALL attach it to the call before persisting the assistant message and SHALL include the same
value in `tool.called` and `model.responded`. The label MUST NOT change the call arguments, the
model prompt, tool resolution, or execution. A failed label lookup MUST NOT fail the turn; the
call stays unlabeled.

#### Scenario: A load_skill call names its Skill

- **WHEN** the model calls `load_skill` with the ID of a Skill in the turn's effective Skill set
- **THEN** the emitted call and the persisted assistant message carry the Skill's name as the label
- **AND** the call arguments still contain the original Skill ID

#### Scenario: A tool supplies no label

- **WHEN** a resolved tool supplies no display label
- **THEN** the call is persisted and emitted without a label

#### Scenario: A call target cannot be resolved

- **WHEN** `load_skill` receives an ID outside the turn's effective Skill set
- **THEN** the call carries no label and the existing tool error is unchanged

#### Scenario: Label resolution fails

- **WHEN** a tool's display-label lookup raises an error
- **THEN** the turn continues with an unlabeled call
