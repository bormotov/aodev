# Spec Delta

## MODIFIED Requirements

### Requirement: Read and expand individual activity rows
Thinking, tool calls, and tool results SHALL have separate, initially collapsed inline rows with distinct icons, hover titles, and accessible names. Rows with visible text SHALL have a trailing chevron. Each row SHALL expand independently in place by pointer or keyboard. Associated calls and results SHALL share an indentation level and preserve their positions in chronological order.

#### Scenario: Read compact activity controls
- **WHEN** reasoning, a tool call, and a result are present
- **THEN** the Thinking row shows a lightbulb and trailing chevron with no visible label
- **AND** the tool rows show their icons and available names and previews without generic Tool or Tool result prefixes

#### Scenario: Read reasoning on disclosure
- **WHEN** the user opens Thinking for a step with reasoning text
- **THEN** the reasoning is visible as literal text with its line breaks
- **AND** empty or whitespace-only reasoning does not create a disclosure

#### Scenario: Reasoning is streaming
- **WHEN** the current assistant step is streaming reasoning and reduced motion is not requested
- **THEN** its lightbulb pulses smoothly with a peak visibly more prominent than the resting icon on the active chat palette
- **AND** the pulse stops when reply text begins, the step advances, the turn waits for user input, or the turn stops

#### Scenario: Reduced motion is requested
- **WHEN** the current assistant step is streaming reasoning and reduced motion is requested
- **THEN** the lightbulb stays static and its Thinking disclosure remains available

#### Scenario: A result arrives with intervening activity
- **WHEN** multiple calls or assistant text appear before an earlier call's result
- **THEN** the result remains in its chronological position at the activity indentation
- **AND** the transcript identifies its matching call without inferring the relationship from adjacency

#### Scenario: A result has no matching call in the available transcript
- **WHEN** a result arrives before its matching call can be resolved or a historical result has no matching call
- **THEN** its own expandable row remains visible without attribution to another call

#### Scenario: Open the same turn during and after execution
- **WHEN** a turn streams a call and a result and later reconciles to stored messages
- **THEN** the call and result appear as separate disclosures in both states
- **AND** reconciliation leaves only one row for each entry

### Requirement: Show streamed turn progress
The UI SHALL build a draft from ordered text and reasoning deltas, tool calls and results. The draft
SHALL distinguish model output by the author's `kind` and `id` together with the step. Each
authoritative `model.responded` message SHALL replace its corresponding draft. Tool results SHALL
remain linked to their calls by call id. A terminal event SHALL stop streaming and refresh persisted
messages; failed and cancelled outcomes SHALL remain visibly marked. Live assistant prose SHALL appear only when reply text is available.

#### Scenario: Multi-step turn completes
- **WHEN** a turn streams assistant output, a tool call and a subsequent assistant response
- **THEN** the UI displays each step in order without duplicating authoritative messages
- **AND** replaces transient reconstruction with the stored transcript when the turn ends

#### Scenario: Failure or cancellation
- **WHEN** a turn fails or is cancelled
- **THEN** the UI displays its failure reason and detail or a cancellation marker respectively

#### Scenario: Authors share a step number

- **WHEN** deltas from distinct authors share a step number and one author produces an authoritative
  response
- **THEN** the UI keeps the authors' content distinct and replaces only the corresponding author's
  draft
- **AND** it retains the existing rendering and event order

#### Scenario: A resumed delta identifies its author

- **WHEN** the first replayed delta arrives after its model request event
- **THEN** the UI associates the delta with the author on the event and assembles its draft

#### Scenario: The UI connects to a server with older v1 stream events

- **WHEN** a model event lacks an event-level author
- **THEN** the UI uses the embedded message author when available and continues to assemble legacy
  step drafts

#### Scenario: The assistant step has no reply text yet
- **WHEN** an active step has no reply text, including when it only has reasoning
- **THEN** the transcript omits “Waiting for response…” and leaves the reply prose area empty
- **AND** any available reasoning is accessible through the Thinking disclosure
- **AND** the reply starts appearing as its text arrives
