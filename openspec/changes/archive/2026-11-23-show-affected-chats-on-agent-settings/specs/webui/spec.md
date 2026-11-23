# Spec Delta

## ADDED Requirements

### Requirement: Agent settings show which chats will be affected

The edit form for an existing agent SHALL show an affected-chat summary immediately above Save and explain that changes apply from each chat’s next turn. The summary SHALL include only chats that reference that agent. It SHALL list up to five recent chat titles, newest-updated first, show “and N more” for any additional recent chats, and show older chats only as an “Earlier” count, including zero. Recent means updated at or after the rolling 24-hour cutoff.

#### Scenario: Recent and older chats span multiple pages
- **GIVEN** the selected agent has seven recent chats and three older chats, and other agents also have chats
- **WHEN** the user opens its edit form and the summary finishes loading
- **THEN** the five most recently updated titles appear above Save with “and 2 more” and “Earlier: 3 chats”
- **AND** titles from older chats and chats for other agents are absent
- **AND** the summary says changes apply from each chat’s next turn

#### Scenario: A chat falls on the cutoff
- **WHEN** one chat was updated exactly 24 hours before the summary is calculated and another was updated just before that cutoff
- **THEN** the first chat is recent and the second contributes only to the earlier count

#### Scenario: Fewer than five recent chats
- **WHEN** the summary has four recent chats, including one without a title
- **THEN** it displays all four, using the standard untitled label where needed and omitting the overflow line

#### Scenario: No matches
- **WHEN** the selected agent has no chats
- **THEN** the summary displays “Earlier: 0 chats” with no recent titles or overflow line

### Requirement: The affected-chat summary is advisory

The Agent form SHALL indicate when the summary is loading or unavailable and only show counts from a complete result for the agent being edited. Summary availability SHALL have no effect on Save validation or submission. The create form SHALL omit the affected-chat summary.

#### Scenario: A later page fails to load
- **WHEN** a sessions page fails after at least one page succeeds
- **THEN** the form displays that the summary is unavailable and offers a retry
- **AND** it retains the draft and the user can submit valid settings directly

#### Scenario: The user switches agents while the summary loads
- **WHEN** the user opens another agent and the previous agent’s request completes
- **THEN** the form displays the new agent’s loading state or result

#### Scenario: Create an agent
- **WHEN** the user opens the create form
- **THEN** the affected-chat summary is absent
