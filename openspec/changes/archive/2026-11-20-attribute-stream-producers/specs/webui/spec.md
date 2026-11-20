# Spec Delta

## MODIFIED Requirements

### Requirement: Show streamed turn progress
The UI SHALL build a draft from ordered text and reasoning deltas, tool calls and results. The draft SHALL distinguish model output by the author's `kind` and `id` together with the step. Each authoritative `model.responded` message SHALL replace its corresponding draft. Tool results SHALL remain linked to their calls by call id. A terminal event SHALL stop streaming and refresh persisted messages; failed and cancelled outcomes SHALL remain visibly marked.

#### Scenario: Multi-step turn completes
- **WHEN** a turn streams assistant output, a tool call and a subsequent assistant response
- **THEN** the UI displays each step in order without duplicating authoritative messages
- **AND** replaces transient reconstruction with the stored transcript when the turn ends

#### Scenario: Failure or cancellation
- **WHEN** a turn fails or is cancelled
- **THEN** the UI displays its failure reason and detail or a cancellation marker respectively

#### Scenario: Authors share a step number

- **WHEN** deltas from distinct authors share a step number and one author produces an authoritative response
- **THEN** the UI keeps the authors' content distinct and replaces only the corresponding author's draft
- **AND** it retains the existing rendering and event order

#### Scenario: A resumed delta identifies its author

- **WHEN** the first replayed delta arrives after its model request event
- **THEN** the UI associates the delta with the author on the event and assembles its draft

#### Scenario: The UI connects to a server with older v1 stream events

- **WHEN** a model event lacks an event-level author
- **THEN** the UI uses the embedded message author when available and continues to assemble legacy step drafts
