# Spec Delta

## MODIFIED Requirements

### Requirement: Failed client tool calls have recorded replies

When lookup or invocation of a client-mode tool fails, the loop SHALL persist a short
executor-authored diagnostic linked to the call id before reporting terminal `tool_error`. The
failure SHALL retain its existing detail and source semantics. The loop SHALL write the diagnostic
and any skipped sibling replies together through the guarded append.

#### Scenario: A client tool fails in a batch

- **WHEN** a client-mode tool call fails after the assistant's call list was stored
- **THEN** the loop records the failure and records a skipped reply for each remaining call in that list
- **AND** the remaining calls are never invoked, and successful earlier results stay in history
- **AND** the next turn has a linked reply for each stored call

#### Scenario: An unknown tool is requested

- **WHEN** the tool registry cannot resolve a client-mode call
- **THEN** the loop records an executor diagnostic that explains the tool is unknown, unavailable or disallowed as applicable and ends the turn with `tool_error`

#### Scenario: A later client-mode turn uses the failed call's history

- **WHEN** a later turn projects history containing the failed tool call
- **THEN** its model input includes the stored explanation linked to that call

## ADDED Requirements

### Requirement: Tool failure replies explain the cause in plain language

An executor-generated tool failure reply SHALL start with `[tool error]` and include a brief plain-language reason when the harness has a safe specific cause. The diagnostic SHALL be bounded and single line. It MUST exclude secrets, raw exception and provider payloads, stack traces, and raw tool argument values. When a safe specific cause is unavailable, it SHALL explain that an internal error prevented the operation.

#### Scenario: An edit fails to find a unique match

- **WHEN** `edit` finds no occurrence of the requested old text or finds multiple occurrences
- **THEN** the reply distinguishes absence from ambiguity without repeating the old or replacement text

#### Scenario: Another tool receives an invalid argument

- **WHEN** a tool rejects a missing or invalid argument with a known reason
- **THEN** the reply identifies the required argument or valid form in words

#### Scenario: A malformed ask_user call reaches the resumable handler

- **WHEN** an eligible client-mode `ask_user` call fails validation
- **THEN** the reply explains the validation problem and the turn ends with `tool_error`
- **AND** no pending user-input request is created

#### Scenario: Unexpected exception contains sensitive data

- **WHEN** a tool raises an unexpected exception containing credentials or a raw payload
- **THEN** the tool reply gives an internal-error explanation without any of that text

#### Scenario: A native callback returns a failure

- **WHEN** invocation or lookup fails during a native tool callback
- **THEN** the active model invocation receives the same safe explanation stored in the linked reply, through the existing continuation path
