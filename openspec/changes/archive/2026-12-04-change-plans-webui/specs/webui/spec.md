# Spec Delta

## ADDED Requirements

### Requirement: Chat shows agent proposals as review cards

With `change-plan-review`, the chat SHALL show one card per reviewer-visible plan in its originating session. Each card SHALL identify the proposing agent by its available label or ID, show the plan state, and display the structured proposal and preview as inert text.

#### Scenario: Review a plan with linked items
- **WHEN** an agent submits a plan with new resources and existing references
- **THEN** the card appears during or after the submitting turn and shows the proposed additions, their names, scopes, relative directories and relationships
- **AND** agents show their backend, model or backend default, and attached Skills
- **AND** prompt and Skill content is readable via disclosure and cannot execute markup or trigger controls

#### Scenario: Preview a plan with known conflicts
- **WHEN** the server reports a conflict or a dependency skip
- **THEN** the card labels affected items as expected to be skipped and explains the safe reason
- **AND** it labels unavailable checks and describes the preview as subject to change before application

### Requirement: Reviewers explicitly decide stored plans in chat

A loaded pending card SHALL offer keyboard-operable Apply and Decline controls. Each decision SHALL originate from deliberate activation of the matching control and send a bodyless request for that plan ID. Chat messages, tool output, and stream events SHALL never trigger a decision. The card SHALL prevent duplicate decisions while its request is in flight.

#### Scenario: Another reviewer action or a lost response changes the record
- **WHEN** a request conflicts with the current lifecycle or the response is lost
- **THEN** the card fetches authoritative detail and presents the returned state before offering any applicable retry
- **AND** it sends no automatic decision retry

#### Scenario: A reviewer returns to an interrupted application
- **WHEN** a card loads with a recorded approval and an applying state
- **THEN** it shows Applying and offers an explicit Resume application action when the browser has no decision in flight
- **AND** it offers no decline action

### Requirement: Chat shows durable plan results

The card SHALL retain the proposal and display authoritative status after a decision. Applied cards SHALL show each item outcome and distinguish created items, conflicts, dependency skips, and failures. Declined cards SHALL remain visible with their declined status and no decision controls.

#### Scenario: Application completes with partial results
- **WHEN** application creates some items and other items conflict, are skipped due to dependencies or fail
- **THEN** the card calls out mixed results and shows each item's outcome, including any safe reason, missing dependency, resource ID or residual relative directory supplied by the API

#### Scenario: The reviewer returns to an older chat
- **WHEN** the reviewer opens or reloads a session with plan history
- **THEN** the chat restores cards from durable plan records, including declined and applied cards
- **AND** card recovery works when the submitting turn is over or retained events have expired

### Requirement: Pending plans are visible in conversation navigation

The chat and session list SHALL visibly and accessibly indicate when a session has at least one plan pending review for the signed-in viewer. The UI SHALL reconcile indicators with current API state and preserve ordinary chat and session navigation when plan reads fail.

#### Scenario: Plans arrive or are decided
- **WHEN** plans are submitted or decided in the open chat
- **THEN** the chat and session row indicators update without a page reload
- **AND** the pending indicator clears only when no plan in that session still awaits review

#### Scenario: The reviewer returns to a session list
- **WHEN** the app loads or regains focus and a loaded session has a pending plan
- **THEN** its row shows the indication even if the session was never opened in this browser

### Requirement: Applied change plans remain browsable after chat ends

The WebUI SHALL offer a read-only Applied change plans list using reviewer-scoped paginated API results. Applied detail SHALL show the proposer, approver and approval time, the submitted proposal, and all recorded item outcomes and effects.

#### Scenario: The originating session was deleted
- **WHEN** a reviewer opens an applied plan whose source session was deleted
- **THEN** its audit remains available from the list or a direct detail URL without requiring the source session to load

### Requirement: Enhanced plan review follows server capability

The WebUI SHALL gate enhanced review requests, chat controls, pending indicators and history navigation on `change-plan-review`.

#### Scenario: Connect to an older server
- **WHEN** the server omits `change-plan-review`
- **THEN** the WebUI issues no enhanced plan requests and ordinary chat remains usable
