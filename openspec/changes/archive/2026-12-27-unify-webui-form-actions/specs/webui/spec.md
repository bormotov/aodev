# Spec Delta

## ADDED Requirements

### Requirement: Form action order and spacing
The WebUI SHALL place whole-form actions in one right-aligned row at the bottom of each form or dialog. Buttons SHALL fit their content. The filled primary action, when present, SHALL come first, followed by secondary actions and then red outlined Delete or Archive. Cancel, Dismiss, Skip or equivalent opt-out SHALL be neutral and last. Adjacent buttons SHALL have a 0.35rem gap, doubled to 0.7rem immediately before the opt-out.

#### Scenario: Edit an existing resource
- **WHEN** the user edits an agent or project with permission to archive or delete it
- **THEN** the row contains Save, then Archive or Delete, then Cancel in visual and keyboard order
- **AND** each action appears once and Save keeps its primary styling even while disabled

#### Scenario: Fewer actions
- **WHEN** only Save and Cancel are available
- **THEN** their gap is 0.7rem with no space reserved for missing actions
- **AND** a lone primary button aligns to the right without stretching

#### Scenario: Start creation
- **WHEN** a catalog offers a primary New or Create button
- **THEN** it uses the same filled emphasis as a form's primary action

### Requirement: Local form controls
Actions that operate on part of a form SHALL be compact, secondary and right-aligned within that part, visually separate from final actions. Removing a draft participant SHALL use neutral styling.

#### Scenario: Configure participants
- **WHEN** editing participants for a new chat or a board run
- **THEN** each available Remove is at the right of its participant and Add is at the right below the list
- **AND** these controls do not submit the form or share the final action row

### Requirement: Button labels and compact presentation
Every WebUI button SHALL have a descriptive nonempty text title and an accessible name. Icon-only actions SHALL expose a hint on hover and keyboard focus. As available width shrinks, action rows SHALL prefer recognizable icons over text before moving secondary actions into an accessible overflow menu. Primary and opt-out actions SHALL remain directly reachable on one line.

#### Scenario: Narrow role editor on a wide screen
- **WHEN** the role editor pane shrinks until its action labels no longer fit
- **THEN** the row adapts to the pane without clipping, wrapping or losing available actions
- **AND** compact controls retain their names, titles, keyboard operation and disabled states
- **AND** widening the pane restores the full labels for normally labelled actions

### Requirement: Confirm irreversible operations
The WebUI SHALL require a separate confirmation dialog before irreversible operations. Destructive confirmation SHALL use a filled red button first with neutral Cancel last and initially focused. Dismissal SHALL leave the resource unchanged.

#### Scenario: Confirm or abandon deletion
- **WHEN** deletion is requested from a form or menu
- **THEN** the dialog identifies the target and preserves any existing impact preview
- **AND** only explicit confirmation proceeds, and closing restores focus to the trigger or a surviving control

### Requirement: Consistent conversation actions
Only eligible main conversation input SHALL offer the paired send and branch icons. Other input submission may use a single upward arrow. Scenario Stop SHALL use the same red square icon as turn Stop while retaining its own cancellation scope and location beside progress.

#### Scenario: Stop a scenario
- **WHEN** Ideas, Review or Debate offers Stop
- **THEN** the titled Stop icon requests cancellation of that run and remains distinct from group Stop all and question Dismiss

## MODIFIED Requirements

### Requirement: Send and cancel turns
Enter SHALL submit nonempty composer text, Shift+Enter SHALL insert a newline, and sending SHALL be disabled during an active turn. A per-turn backend override SHALL be optional. Stop SHALL request cancellation and reflect the actual returned or streamed outcome. When a submitted message or chat command is accepted and the input is cleared, the textarea SHALL return to its one-line resting height, including when it was expanded by pasted multi-line text.

#### Scenario: Submit a turn
- **WHEN** a turn is accepted
- **THEN** the user message appears immediately, is reconciled by its returned id, and streaming begins

#### Scenario: Busy session on send
- **WHEN** sending returns `409 session_busy`
- **THEN** the UI obtains the active turn from the session and attaches to it without presenting the unsent text as stored

#### Scenario: Use the compact composer
- **WHEN** the conversation composer is empty
- **THEN** the textarea occupies one line plus padding and has an accessible name
- **AND** it grows to about eight lines as the user types, then scrolls internally
- **AND** an accessible Send icon remains visible inside the control whether or not there is a draft
- **AND** during an active turn, the Send icon is replaced by an accessible square Stop icon
- **AND** the Stop icon uses the red danger color treatment

#### Scenario: Reset height after sending pasted text
- **WHEN** a user pastes and submits multi-line text and the server accepts the message or command
- **THEN** the input is cleared and the textarea returns to its one-line resting height

### Requirement: Answer or dismiss the entire request
The WebUI SHALL submit one answer per question using valid selections or nonblank free text. Dismiss SHALL require no answers. Ordinary submission or dismissal SHALL resolve the original turn's request. Branch submission SHALL leave it answerable. The card SHALL prevent duplicate actions during submission and preserve editable answers after a retryable failure while the request remains pending.

#### Scenario: Submit mixed answers
- **WHEN** the user selects options for one question and uses free text for another
- **THEN** Submit sends their answers together and the original turn continues without another chat message
- **AND** each answer includes exactly one answer type and meets its selection cardinality

#### Scenario: Decline a request
- **WHEN** the user chooses Dismiss with an incomplete form
- **THEN** the WebUI dismisses the entire request and the original turn continues with a declined outcome

#### Scenario: A submission loses a race
- **WHEN** a request has already been resolved or cancelled elsewhere
- **THEN** the WebUI refreshes the current session and shows the confirmed state without recording or presenting the attempted answer as accepted

#### Scenario: Submission fails while the request is still pending
- **WHEN** a submission fails and the request remains actionable
- **THEN** the WebUI reports the problem, keeps the draft answers and allows retry
