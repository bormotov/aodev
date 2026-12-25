# Spec Delta

## MODIFIED Requirements

### Requirement: Remember accepted recipients
Each ordinary user message SHALL address a nonempty set of agent membership IDs. With mention routing, recognized agent targets SHALL replace any valid selection for that message alone, leaving the remembered set unchanged. Otherwise explicit recipients SHALL become the default on acceptance and omission SHALL use the remembered set, initially all. Rejection, failure, cancellation and reload MUST NOT alter that default.

#### Scenario: Repeat a subset
- **WHEN** a first message omits recipients in a chat with A, B and C
- **THEN** all three answer
- **WHEN** a later message selects C and A, C fails and the user reloads and sends without specifying recipients
- **THEN** A and C are selected again

#### Scenario: Temporary override
- **WHEN** A is remembered and a user sends "@C @B @C" in mention mode with A selected in a group ordered A, B, C
- **THEN** B then C answer one shared message and the next send without mentions or selection goes to A

#### Scenario: No agent target
- **WHEN** the user sends "@Unknown @user" in mention mode with B selected
- **THEN** only B answers and B becomes the default
