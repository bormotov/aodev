# Spec Delta

## ADDED Requirements

### Requirement: Inline collection previews in both board views

Project and Session board cards SHALL show Results with up to three newest result sheet icons followed by up to three newest output paperclips when preview data is available. Each group SHALL show its own visible + immediately after its icons only when its total exceeds three. Inputs SHALL remain in Artifacts. Icons and overflow controls SHALL have native titles, accessible names and keyboard hints. Each + SHALL identify the collection and hidden count to assistive technology and in its hint.

#### Scenario: Two results and three documents

- **WHEN** two results together publish three outputs
- **THEN** the collapsed card shows two sheets and three paperclips without overflow controls
- **AND** sheet hints include available attribution, localized time and summary excerpt with outcome fallback, and paperclip hints identify change, document and applicable selector

#### Scenario: Only one group overflows

- **WHEN** four results publish exactly three outputs
- **THEN** a single + appears between sheets and paperclips
- **WHEN** two results publish four outputs
- **THEN** a single + follows the paperclips

#### Scenario: Both groups overflow

- **WHEN** four results publish five outputs
- **THEN** three sheets, a text +, three paperclips and an output + appear in that order
- **AND** the text + toggles only the complete list of result texts with attribution and outcome
- **AND** the output + toggles only published artifacts with their owning result identifiable
- **AND** both lists can remain open and closing either preserves the other and Sessions

### Requirement: Navigate individual results and full history

The Results label SHALL toggle complete existing inline history including output links, reports and produced tasks. A sheet SHALL open history at its exact result. An available paperclip SHALL open the exact OpenSpec selection in the current host with Back support. Filtered lists SHALL support the entire paged collection. Collapsed cards SHALL NOT fetch history per card.

#### Scenario: Reach an older output

- **WHEN** the output list is expanded and the next history page contains no outputs
- **THEN** later outputs remain reachable until pagination ends and only published links appear
- **AND** unavailable and ambiguous targets are explained and disabled

#### Scenario: Keyboard navigation

- **WHEN** a user activates a sheet by keyboard
- **THEN** its result receives focus after loading and the full history remains navigable
- **AND** collapsing returns focus to a visible control

#### Scenario: Older provider

- **WHEN** preview data is absent
- **THEN** existing count and on-demand history remain available without fabricated icons or totals
- **AND** missing output support does not hide supported sheet previews

## MODIFIED Requirements

### Requirement: Linked sessions on project cards

With task-session-links or legacy summaries, both views SHALL show a Sessions toggle, up to three session icons and a separate + for overflow. Available icons SHALL link to chats with title and localized association time in native and accessible hints. Unavailable icons SHALL be muted disabled buttons with both hints. Running and waiting indicators SHALL match the sidebar and refresh while visible and on return.

#### Scenario: Identify the taker

- **WHEN** a card has a taker
- **THEN** the footer shows the taker icon before linked sessions and any overflow control
- **AND** human and agent takers have distinct icons with native title and accessible hints
- **AND** an agent hint uses the agent name when available and a generic agent label otherwise

#### Scenario: Many sessions

- **WHEN** five sessions are linked including an older session waiting for input
- **THEN** the three displayed slots prioritize waiting, then running, then other sessions and the card shows + with a hint identifying two hidden sessions
- **AND** opening the session + reveals the complete linked conversations inline with their origins when supported, retaining access to separate newest-first launch history, unavailable entries and supported results

#### Scenario: No preview data

- **WHEN** the server supports runs without summaries
- **THEN** cards offer history on demand without fabricating counts or loading every card's history
- **AND** a known zero count shows no session icons
