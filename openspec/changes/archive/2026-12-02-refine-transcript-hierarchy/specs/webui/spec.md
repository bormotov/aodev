# Spec Delta

## MODIFIED Requirements

### Requirement: Document-like transcript blocks
The transcript SHALL remain a single document. User messages SHALL have a distinct palette-derived background band across the transcript content width. Agent prose and activity SHALL share the document background. User and agent prose SHALL share alignment and type size, with readable contrast on their respective backgrounds. Spacing SHALL distinguish contributions and paragraphs. Compact auxiliary rows SHALL be indented under the relevant agent contribution.

#### Scenario: Read adjacent contributions
- **WHEN** adjacent contributions from different authors are visible in a conversation
- **THEN** their text shares a left edge
- **AND** the user message has a distinct background band while the agent contribution uses the document background
- **AND** both contributions retain the document layout without card borders

#### Scenario: A user message is awaiting persistence
- **WHEN** the conversation shows an optimistic user message and then reconciles it with the stored message
- **THEN** the user background remains visible across the transition

#### Scenario: Read different content kinds in one contribution
- **WHEN** an assistant contribution contains prose and auxiliary content such as reasoning, a tool call, generation details, or an unknown part
- **THEN** the auxiliary rows share the document background and use indentation and secondary typography to show their relationship to the prose

### Requirement: Configurable transcript palettes
The WebUI SHALL support blue, brown, and sand palettes selected by application configuration and applied when the page loads. Blue SHALL be the default. Sand SHALL use readable light-theme text and brown and blue SHALL use dark palette tones. Theme variables SHALL supply the document surface, user background, and foreground colors without component-specific palette changes.

#### Scenario: Load with the default palette
- **WHEN** the configured palette is absent
- **THEN** the WebUI uses the blue palette

#### Scenario: Load with a configured palette
- **WHEN** the application configuration selects brown or sand
- **THEN** the WebUI applies that palette to the document surface, user background, and their foregrounds at load time
- **AND** it does not require a runtime palette control

## ADDED Requirements

### Requirement: Identify transcript authors at contribution boundaries
User contributions SHALL begin with their text and retain an accessible author label. Each consecutive contribution by the same agent SHALL begin with one author heading containing a small agent icon and the matching session participant name when available. A new user contribution or change of agent author SHALL begin a new contribution. Tool results SHALL retain their own message identity and SHALL NOT cause a repeated agent heading between steps of the same contribution.

#### Scenario: Read several steps by one agent
- **WHEN** a user message is followed by multiple steps by a named agent, including a linked tool result between steps
- **THEN** the user text has no visible role heading
- **AND** the agent name and icon appear once at the start of the agent contribution

#### Scenario: The agent author changes or has no label
- **WHEN** the next assistant message has a different author identity
- **THEN** a new heading uses the matching participant label or a neutral Agent label if none is available
- **AND** the UI does not attribute the message to another participant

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
- **THEN** its lightbulb gently pulses
- **AND** it is static after the step advances, when the turn stops, and when reduced motion is requested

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

### Requirement: Preview compact tool activity
The WebUI SHALL display readable tool argument and result previews as literal text in their disclosure labels when suitable. Each preview SHALL fit one line, with ellipsis when shortened and the trailing chevron visible. Expanded rows SHALL expose the full available content.

#### Scenario: A call and its result have short values
- **WHEN** an exec call contains a short command and its result is short plain text
- **THEN** the call shows the command and the result shows its text in their respective labels
- **AND** expanding either row shows the complete arguments or result respectively

#### Scenario: A result has no useful short preview
- **WHEN** the result is empty or contains structured output that has no useful plain-text preview
- **THEN** the result still has an identifiable row with its full available output on disclosure

### Requirement: Keep generation details and notable states available
Routine generation metadata SHALL be initially collapsed behind an icon-only document disclosure with a hover title and an accessible name. Actionable structured questions, failed or cancelled turn outcomes, and explicitly known tool failures SHALL remain apparent without opening routine activity or details. A returned result alone SHALL NOT imply success.

#### Scenario: Read an answer with generation metadata and an actionable question
- **WHEN** an assistant generation has model and token metadata and the turn requests structured user input
- **THEN** the question remains directly actionable in the document
- **AND** the model and token metadata can be read by expanding the generation details

#### Scenario: Read an unclassified or failed result
- **WHEN** a tool returns data without a known status
- **THEN** the result appears without a success claim
- **AND** when a failure is supplied explicitly, its status remains visible while collapsed
