# Spec Delta

## ADDED Requirements

### Requirement: Show the audience of group messages
Eligible group views SHALL identify effective recipients by name alongside each ordinary user request, including selections made without mentions. Visible agent replies SHALL identify their audience as the user and distinguish peer speakers from the user even when only a peer remains in view. Recipient annotations are independent of conditional author labels. Preserve attribution through continuations, summaries and estimates without changing the shared text.

#### Scenario: Earlier task for a peer
- **WHEN** A alone was selected for "edit this" and B later receives "review this"
- **THEN** B sees the first request addressed to A, A's visible reply to the user and the second request addressed to B

#### Scenario: Independent answers
- **WHEN** A has answered @all and B continues the same input after approval
- **THEN** B sees all addressed names but no answer from A to that input or private peer content

#### Scenario: Incomplete historical information
- **WHEN** an old input lacks reliable recipient records
- **THEN** its audience is shown as unknown without inferring it from the current selection or old text
