## MODIFIED Requirements

### Requirement: A turn emits text deltas before the aggregated response
Between `ModelRequested` and `ModelResponded`, a turn MUST emit a `ModelDelta` for each nonempty text or reasoning delta in order, identifying its part type. An empty delta that carries no other change MUST NOT produce a `ModelDelta`. A chunk carrying meaningful state such as token usage or other metadata MUST remain available in the turn's persisted diagnostic/accounting record even when it produces no content delta. `ModelResponded` MUST carry the fully aggregated assistant message.

#### Scenario: Delta ordering
- **WHEN** the backend streams several nonempty text or reasoning deltas during one step
- **THEN** the turn emits one `ModelDelta` per nonempty delta in the same order
- **AND** every `ModelDelta` appears after `ModelRequested` and before `ModelResponded`

#### Scenario: Empty reasoning chunk has no other change
- **WHEN** the backend produces an empty reasoning delta with no usage or other metadata change
- **THEN** the turn does not emit or persist a standalone `ModelDelta` for that chunk
- **AND** the chunk remains represented in the persisted backend diagnostic record

#### Scenario: Empty content chunk carries usage or metadata
- **WHEN** a backend response has no content text but carries token usage or other meaningful metadata
- **THEN** the turn emits no empty `ModelDelta`
- **AND** the usage or metadata is retained in the persisted response and accounting records

#### Scenario: Aggregated response
- **WHEN** the deltas for a step have been emitted
- **THEN** `ModelResponded` carries the ordered parts and all tool calls
- **AND** the terminal event is unchanged
