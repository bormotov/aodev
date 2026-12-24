# Spec Delta

## ADDED Requirements

### Requirement: Compact the acting participant's context
Explicit compaction SHALL use the same participant view as generation for summary input and before-and-after context size comparisons. It SHALL preserve complete exchanges and keep boundary IDs and memory coverage positions tied to the original committed transcript. Existing single-agent compaction outcomes SHALL remain unchanged.

#### Scenario: Summarize a projected prefix
- **WHEN** an older prefix includes a user's input and another agent's visible reply, reasoning and private tool activity
- **THEN** the summarizer receives attributed incoming text and no private activity from that agent
- **AND** increasing only the size of that private activity cannot make the context reducible

#### Scenario: Retain the original boundary
- **WHEN** filtering or grouping changes the number of messages in the view
- **THEN** a successful compaction records the original last covered message ID and source positions
- **AND** replay shows the summary once followed by the retained view without splitting a tool exchange
