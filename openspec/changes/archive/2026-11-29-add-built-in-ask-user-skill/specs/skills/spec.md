# Spec Delta

## ADDED Requirements

### Requirement: Eligible turns offer built-in guidance for asking the user

When `ask_user` is callable and a built-in `asking-the-user` Skill is available from the configured roots, the turn SHALL offer it through the normal on-demand Skill mechanism without requiring a saved attachment. An already effective same-name Skill SHALL take precedence. Automatic inclusion SHALL be scoped to the turn.

#### Scenario: Clean installation or upgrade

- **WHEN** an eligible turn starts on a clean installation or an upgraded installation using the default built-in root, and the agent has no effective namesake
- **THEN** the model sees the built-in Skill's description and can load its body
- **AND** saved agent and session Skill references retain their existing values

#### Scenario: The tool is unavailable for this turn

- **WHEN** the current turn lacks a usable input adapter or checkpoint path, or the selected backend uses native or no-tool execution
- **THEN** the runtime does not automatically offer the built-in guide, even if the server advertises user input

#### Scenario: A namesake is already effective

- **WHEN** an eligible turn already has an effective Skill named `asking-the-user`
- **THEN** the model sees one entry and can load the existing effective definition

#### Scenario: The configured roots omit the guide

- **WHEN** none of the effective built-in roots supplies the guide
- **THEN** an eligible turn continues with its existing Skill set

### Requirement: The guide teaches when to ask and how to write questions

The bundled Skill SHALL be short and written in English. Its description SHALL state when to load it. The body SHALL teach judgment about interrupting the user, composing questions, and continuing after dismissal or without a user. The tool description remains the source for call mechanics.

#### Scenario: Evidence can settle the ambiguity

- **WHEN** the guide addresses ambiguity that could be settled from the user's prior statements, available files, memory, or system state
- **THEN** it directs the model to consult that evidence first
- **AND** it advises asking only when unresolved uncertainty materially changes the result
- **AND** it rules out trivial confirmations, repeated questions for information already given, and requests for secrets

#### Scenario: Several material decisions need the user's input

- **WHEN** the guide addresses questions worth asking
- **THEN** it directs the model to group related questions in one call and make each understandable on its own even after a delay
- **AND** it calls for a few short, distinct options with the recommendation first and explains that the built-in free-text path makes an explicit “Other” option unnecessary

#### Scenario: No answer will be supplied

- **WHEN** the guide addresses dismissal or work without a user who can answer
- **THEN** it advises proceeding after dismissal with a stated assumption when viable, or stopping if the missing decision blocks meaningful progress
- **AND** it advises making a decision independently from available evidence when no user is available
