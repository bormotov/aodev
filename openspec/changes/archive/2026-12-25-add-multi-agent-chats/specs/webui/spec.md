# Spec Delta

## ADDED Requirements

### Requirement: Create a group
With multi-agent-chats, New chat SHALL support one to four ordered agent selections with independent session roles and distinct names. Single-agent chats SHALL retain their existing presentation and behavior. Servers without the capability SHALL receive existing requests only.

#### Scenario: Repeat an agent
- **WHEN** a user adds an eligible agent twice
- **THEN** they can distinguish the names, choose different roles and submit both in displayed order
- **AND** blank or duplicate names prevent group submission

### Requirement: Choose recipients
The group composer SHALL allow one, several or all agents, initially selecting all and restoring the last accepted selection on reopen. It MUST prevent empty sends and competing submissions while busy.

#### Scenario: Address one participant
- **WHEN** the user sends to Reviewer alone and reopens the chat
- **THEN** Reviewer alone is selected and the user can select everyone for the next message

### Requirement: Follow named answers
The group transcript SHALL identify every live and persisted answer and failure by participant display name. The UI SHALL distinguish the current participant, approval requester and ordered waiting participants, restoring progress from HTTP after reconnect. It SHALL offer separate controls to stop the current turn or all work for the message.

#### Scenario: Reopen during approval
- **WHEN** Reviewer has answered, Author awaits approval and Editor is queued
- **THEN** reopening shows Reviewer's named answer, Author's approval request and Editor waiting
- **AND** stopping only Author advances to Editor without another send

### Requirement: Preserve the group draft and controls
While any group answer is pending, the WebUI SHALL disable sending by button and keyboard, preserve typed text and keep stop controls and applicable approval actions available. A raced `409 answers_pending` SHALL preserve the draft. Single-agent sending behavior MUST remain unchanged.

#### Scenario: Draft during approval
- **WHEN** a user types a follow-up while the only selected agent in a group awaits approval
- **THEN** the draft remains editable, sending is disabled and the user can answer the approval or stop work
- **AND** sending becomes available with the draft intact when the queue closes

#### Scenario: Recover after restart
- **WHEN** the client reconnects after the server closes interrupted group turns
- **THEN** stale waits and busy indicators clear and the user can send again

### Requirement: Display group cancellations
The UI SHALL distinguish retained partial answers marked cancelled from participants cancelled before starting, including after reload.

#### Scenario: Stop all during streaming
- **WHEN** the user stops all after seeing part of A's answer with B queued and reloads
- **THEN** A's visible text appears once with a cancelled marker and B is shown as cancelled without an answer
