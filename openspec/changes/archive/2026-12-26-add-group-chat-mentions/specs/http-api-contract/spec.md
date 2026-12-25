# Spec Delta

## ADDED Requirements

### Requirement: Negotiate group mentions
Servers supporting mentions SHALL advertise group-chat-mentions alongside multi-agent-chats and expose boolean mentions_enabled on full Sessions. It SHALL be derived from roster eligibility, never set by a client. New groups SHALL reject names that are not mentionable.

#### Scenario: Reserved name
- **WHEN** a client creates a group with agents named User and Reviewer
- **THEN** HTTP 400 validation_error is returned and no session is created

#### Scenario: Legacy incompatible group
- **WHEN** a stored group has a multiword or reserved participant name
- **THEN** mentions_enabled is false and mention syntax remains literal

### Requirement: Opt into routing on both sends
createTurn and submitSessionInput SHALL accept optional boolean group_mentions on ordinary group messages. True enables mention routing on eligible sessions for either text or content. Omission or false preserves existing routing. Invalid field types, true outside eligible ordinary input or invalid recipient_ids even alongside mentions SHALL return 400 validation_error without mutation. Existing busy and success responses apply.

#### Scenario: Override on either endpoint
- **WHEN** a client selects B and sends @A with group_mentions true
- **THEN** HTTP 202 and Location identify A's turn and Session recipient_ids retain their previous value

#### Scenario: Literal text
- **WHEN** a client selects B and sends @A without the field
- **THEN** B alone answers and becomes the default

### Requirement: Read message addressing
In eligible sessions newly stored ordinary user messages SHALL expose addressed_participant_ids in membership order and a boolean mentions_applied indicating whether parsing was enabled. New visible assistant messages SHALL expose boolean needs_user_attention according to @user. These response fields SHALL survive reload. Historical records without metadata MUST NOT imply a mention or attention flag.

#### Scenario: Reload after cancellation
- **WHEN** a message addressed to A and B has a committed reply calling @user and B is cancelled before starting
- **THEN** history shows both addressed IDs and the attention flag on the reply even after the queue clears
