# Spec Delta

## ADDED Requirements

### Requirement: The tool description states the decision policy

The advertised `ask_user` description SHALL direct the model to ask before continuing when missing information or uncertainty could materially affect scope, externally observable behavior, compatibility, or acceptance criteria. It SHALL state that waiting for the user is a normal part of the workflow, forbid material decisions or guesses on the user's behalf, and permit reasonable assumptions for minor details when recorded.

#### Scenario: Material uncertainty arises

- **WHEN** the model lacks information that could materially change scope, externally observable behavior, compatibility, or acceptance criteria
- **THEN** the advertised description directs it to ask before continuing
- **AND** it presents the resulting wait as an expected part of the workflow rather than an error

#### Scenario: Only a minor detail is unresolved

- **WHEN** the missing detail cannot materially change the result
- **THEN** the description permits a reasonable assumption
- **AND** it requires that assumption to be recorded
- **AND** it still forbids making a material decision on the user's behalf

### Requirement: The tool description retains call mechanics

The advertised `ask_user` description SHALL retain the call mechanics: each question is single- or multiple-choice with short option labels, and the user may also answer any question in free text.

#### Scenario: The model inspects the tool before calling

- **WHEN** the model reads the advertised description
- **THEN** it learns the choice modes, the short-label option form, and the free-text answer path
- **AND** the JSON parameter schema remains the authority for argument structure
