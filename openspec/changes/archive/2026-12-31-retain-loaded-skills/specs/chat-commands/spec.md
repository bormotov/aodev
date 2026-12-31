# Spec Delta

## MODIFIED Requirements

### Requirement: Compact the acting participant's context
Explicit compaction SHALL use the same participant view as generation for summary input and before-and-after context size comparisons. It SHALL preserve complete exchanges and keep boundary IDs and memory coverage positions tied to the original committed transcript. Eligible loaded Skills SHALL survive independently of summary text. Count them once on both sides. Unaffected single-agent outcomes SHALL remain unchanged.

#### Scenario: Summarize a projected prefix
- **WHEN** an older prefix includes a user's input and another agent's visible reply, reasoning and private tool activity
- **THEN** the summarizer receives attributed incoming text and no private activity from that agent
- **AND** increasing only the size of that private activity cannot make the context reducible

#### Scenario: Retain the original boundary
- **WHEN** filtering or grouping changes the number of messages in the view
- **THEN** a successful compaction records the original last covered message ID and source positions
- **AND** replay shows the summary once followed by the retained view without splitting a tool exchange

#### Scenario: Load before the boundary

- **WHEN** a successful load falls entirely inside the removed prefix and the same participant continues after two successive compactions and restart
- **THEN** the next request contains the full eligible current body exactly once even if the summary never mentions it
- **AND** the removed exchange stays outside replay and the retained body is not inserted into the summary or persistent memory

#### Scenario: Load on both sides

- **WHEN** a Skill was loaded before the boundary and loaded again in the retained suffix
- **THEN** the projected request contains one copy, complete suffix exchanges and no invented tool results
- **AND** the participant's retained instructions remain independent of other participants' checkpoints

#### Scenario: No real reduction

- **WHEN** the candidate context including retained instructions is no smaller than the current projection
- **THEN** compaction remains a no-op and does not drop instructions to make the candidate fit
