# Spec Delta

## ADDED Requirements

### Requirement: Detect consecutive repetition during streamed generation

The harness SHALL watch contiguous text or reasoning in each incremental model response. It SHALL detect adjacent exact copies of a fragment when its shortest repeating unit meets the configured minimum length and repeat count. Detection SHALL be independent of delta chunk boundaries and preserve case, whitespace, and Unicode code points.

#### Scenario: A reasoning fragment repeats across chunks
- **WHEN** a genuinely streaming response reaches the configured repeat count for an eligible fragment split across reasoning deltas
- **THEN** the harness detects the repetition before requesting more output
- **AND** rechunking the same reasoning text yields the same interruption point

#### Scenario: A short pattern cannot be grouped to qualify
- **WHEN** a long run consists of exact copies of a unit shorter than the configured minimum
- **THEN** grouping several copies together does not make the run eligible

#### Scenario: Boundaries end a repetition run
- **WHEN** copies are separated by different text, a switch between text and reasoning, a tool call, or a new completion or message
- **THEN** copies on opposite sides of that boundary do not count as one run

#### Scenario: Ordinary structured output completes
- **WHEN** a table, code sample, or list repeats its layout while varying its values and contains no eligible run of exact copies
- **THEN** the harness lets generation finish normally

#### Scenario: The backend returns a completed response
- **WHEN** an adapter exposes output only after generation has already completed, even if it wraps that output in delta chunks
- **THEN** the harness skips repetition detection

### Requirement: Repetition stops the active generation and preserves partial output

On detection, the harness SHALL stop consuming the active backend stream and request immediate termination through its cleanup path. It SHALL preserve the ordered answer and reasoning through the triggering character as an interrupted assistant message. It SHALL then end the turn once with reason `repetition_detected`, attributed to the turn agent, without starting another completion or invoking a queued tool call.

#### Scenario: Detection occurs before the end of a chunk
- **WHEN** a text delta contains the last character needed to confirm a repetition followed by more text
- **THEN** the published deltas and stored partial message end at that character
- **AND** final model or usage metadata unavailable at interruption is left unset

#### Scenario: Earlier tool work is already committed
- **WHEN** a repeat is detected after a tool call and result have already been committed
- **THEN** the earlier records are kept and the partial message follows them
- **AND** any tool request buffered for the interrupted segment and not already executed is discarded

#### Scenario: The user chooses how to proceed
- **WHEN** a repetition interrupts the response
- **THEN** no automatic retry or sampling change occurs
- **AND** the session can accept a subsequent user turn
