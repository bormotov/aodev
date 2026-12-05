# Spec Delta

## MODIFIED Requirements

### Requirement: Tool failure replies explain the cause in plain language

An executor-generated tool failure reply SHALL start with `[tool error]` and include a brief
plain-language reason when the harness has a safe specific cause. The diagnostic SHALL be bounded
and single line. It MUST exclude secrets, raw exception and provider payloads, stack traces, and
raw tool argument values. When a safe specific cause is unavailable, it SHALL explain that an
internal error prevented the operation.

For an `exec` launch failure, the diagnostic MAY include the executable display name derived from
the parsed launch target. The name MUST be bounded, single line, and sanitized. The diagnostic
MUST omit the name when it cannot be safely displayed and exclude the executable directory, working
directory path, and remaining command arguments.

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
- **THEN** the active model invocation receives the same safe explanation stored in the linked
  reply, through the existing continuation path

#### Scenario: Exec reports an executable launch failure

- **WHEN** an `exec` diagnostic can safely identify the executable
- **THEN** the tool reply includes the executable display name and omits any directory and other arguments
