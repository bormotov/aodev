# Spec Delta

## ADDED Requirements

### Requirement: Compact conversation header
The conversation header SHALL use minimal vertical space for its title, backend, message count, activity date, and actions. Backend badges and the actions control SHALL use compact sizing consistent with the reduced header.

#### Scenario: View a conversation header
- **WHEN** a user opens a conversation with backend and activity metadata
- **THEN** its title and available metadata remain readable in a compact header
- **AND** the actions control and badges do not inflate the header height

### Requirement: Document-like transcript blocks
Transcript fragments SHALL share one document surface that MAY differ from the page background. Adjacent fragments SHALL share horizontal bounds and meet without gaps, card borders, or added padding at their edges. Ordinary paragraph spacing SHALL remain available within the document. Fragment backgrounds SHALL follow the content kind in the active palette.

#### Scenario: Read adjacent contributions
- **WHEN** adjacent contributions from different authors are visible in a conversation
- **THEN** their background bands share left and right edges and meet without an intervening strip of page background
- **AND** neither fragment adds padding that insets its content from its edges

#### Scenario: Read different content kinds in one contribution
- **WHEN** an assistant contribution contains prose and auxiliary content such as reasoning, a tool call, generation details, or an unknown part
- **THEN** the prose and auxiliary content use their respective palette tones in adjoining bands on the same surface
- **AND** unknown parts use the auxiliary background tone

### Requirement: Configurable transcript palettes
The WebUI SHALL support blue, brown, and sand palettes selected by application configuration and applied when the page loads. Blue SHALL be the default; sand SHALL use readable light-theme text and brown and blue SHALL use dark palette tones. Palette colors SHALL be supplied through theme variables, and adding a palette SHALL NOT require component-specific color changes.

#### Scenario: Load with the default palette
- **WHEN** the configured palette is absent
- **THEN** the WebUI uses the blue palette

#### Scenario: Load with a configured palette
- **WHEN** the application configuration selects brown or sand
- **THEN** the WebUI applies that palette at load time to user, assistant text, tool result, and auxiliary blocks
- **AND** it does not require a runtime palette control

## MODIFIED Requirements

### Requirement: Display the complete persisted transcript
The UI SHALL fetch all message pages in ascending order and render typed content parts by role, including user and assistant text, collapsed reasoning, and collapsible tool calls and results with formatted JSON. Unknown response fields SHALL be ignored. Unknown content part types SHALL render as collapsed auxiliary blocks that identify the unsupported type without displaying its payload.

#### Scenario: Messages span pages
- **WHEN** a session has more messages than one page
- **THEN** the UI displays all pages in their stored order

#### Scenario: Unknown content part
- **WHEN** a persisted message contains a content part type the WebUI does not recognize
- **THEN** the WebUI displays a collapsed auxiliary block identifying that type
- **AND** it does not display the unknown part's payload
