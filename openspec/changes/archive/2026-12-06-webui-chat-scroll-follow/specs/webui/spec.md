# Spec Delta

## ADDED Requirements

### Requirement: Respect the chat reader's scroll position

Chat SHALL start with auto-scroll enabled and follow rendered transcript growth in the page content region. When the user scrolls away from the bottom, chat SHALL pause auto-scroll and keep the current reading position as updates arrive. A manual return to the bottom SHALL resume auto-scroll and clear the divider and down arrow. A green or gray status dot SHALL indicate enabled or paused auto-scroll respectively, with an accessible text equivalent.

#### Scenario: Scroll up during a streaming reply

- **GIVEN** the transcript is following a live reply at the bottom
- **WHEN** the user scrolls up and further text or reasoning arrives
- **THEN** the current reading position stays in view as the reply continues growing below
- **AND** the auto-scroll status changes to gray with an accessible paused label

#### Scenario: Return to the bottom manually

- **GIVEN** auto-scroll is paused
- **WHEN** the user manually reaches the bottom
- **THEN** the divider and down arrow disappear and the status changes to green with an accessible enabled label
- **AND** further transcript growth follows the bottom again

#### Scenario: Open another conversation

- **WHEN** the user opens another conversation while auto-scroll is paused
- **THEN** the opened conversation starts with auto-scroll enabled and follows its loading transcript

### Requirement: Mark the boundary after completed transcript content

When auto-scroll pauses, chat SHALL place one thin horizontal divider labelled `New messages` after the latest complete transcript item at that moment, before any unfinished assistant draft. Calls and results presented as separate tool rows SHALL count as complete transcript items when displayed. The divider SHALL stay at its original logical boundary as the transcript grows, including through turn completion and message reconciliation.

#### Scenario: Pause while reasoning grows after tool activity

- **GIVEN** a tool call is displayed immediately before an assistant reasoning draft
- **WHEN** the user scrolls up while that draft is growing
- **THEN** the divider appears between the call and the reasoning
- **AND** subsequent reasoning and reply text stay on the same side of the divider, with their Markdown structure intact

#### Scenario: Pause between replies

- **GIVEN** all currently rendered transcript items are complete
- **WHEN** the user scrolls up before any new item appears
- **THEN** the divider appears immediately after the last complete item
- **AND** later transcript items appear below that boundary

#### Scenario: Reconcile live transcript entries

- **GIVEN** auto-scroll is paused and a divider separates completed activity from a streaming reply
- **WHEN** equivalent stored history replaces the live entries after the turn
- **THEN** the reading position and divider boundary are preserved
- **AND** there is exactly one divider until the user returns to the bottom

### Requirement: Return to the latest chat content in two stages

While auto-scroll is paused, chat SHALL show a keyboard-operable down-arrow button at the lower left of the chat content viewport. Its first activation SHALL bring the divider into view and show as much content after it as fits while keeping it visible. If content remains below the viewport, auto-scroll SHALL remain paused and the button SHALL remain available. The next activation SHALL scroll to the bottom, resume auto-scroll and remove the button and divider.

#### Scenario: More content follows the divider than fits in the viewport

- **WHEN** the user activates the down arrow for the first time since pause
- **THEN** the divider is visible and the arrow remains available while content remains below
- **AND** additional updates keep the viewport paused until the user activates the arrow again or manually reaches the bottom

#### Scenario: Reach the end on the first activation

- **WHEN** the user activates the down arrow and the remaining content fits in the viewport with the divider
- **THEN** chat reaches the bottom and resumes auto-scroll
- **AND** the arrow and divider disappear without a second activation
