# Spec Delta

## ADDED Requirements

### Requirement: Optional execution identity on v1 output
Message responses, including messages embedded in events, and run-produced events SHALL expose the opaque turn_id when linked. Existing event identifiers SHALL agree with the originating turn. Unlinked records SHALL omit the field. Clients MUST NOT supply execution identity in createTurn input.

#### Scenario: Compare history with live output
- **WHEN** a client streams a tool turn and later reads its committed messages
- **THEN** the input, assistant and tool messages and their live representations carry the accepted turn ID and the terminal event agrees with its nested turn

#### Scenario: Read older messages
- **WHEN** a page spans unlinked history and a new turn
- **THEN** only linked messages include turn_id and ordering and pagination are preserved

#### Scenario: Attempt to choose a turn ID
- **WHEN** createTurn input includes turn_id
- **THEN** validation rejects it with HTTP 400 without admitting a turn
