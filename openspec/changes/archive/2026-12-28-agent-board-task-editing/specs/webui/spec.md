## ADDED Requirements

### Requirement: Inline board edit review

Chat SHALL render a dedicated inline approval form for each pending board edit. It SHALL identify the requesting participant, project and card, show the short reason and render the server-provided unified diff for changed fields only. Apply changes SHALL be the filled primary action on the left. Reject SHALL be the neutral final action on the right. Keyboard and stacked layouts SHALL preserve this order.

#### Scenario: Inspect and decide

- **WHEN** a user reviews a multiline proposal
- **THEN** labelled fields show literal context, additions and removals using prefixes and distinct styling independent of color
- **AND** the user can inspect all changes before explicitly applying this preview or rejecting it, without a reusable option or preselected acceptance

#### Scenario: Prevent accidental approval

- **WHEN** a user types agreement in the composer, submits an informational question or presses Enter outside the focused approval action
- **THEN** no edit acceptance is sent
- **AND** unknown or incomplete previews never fall back to an enabled generic approval button

#### Scenario: Record the outcome

- **WHEN** a review resolves or is invalidated by another writer
- **THEN** its controls cease accepting input and its comparison and labelled outcome remain visible in transcript order after reload
- **AND** stale proposals explain that the card changed and require a new proposal

#### Scenario: Multiple participants and recovery

- **WHEN** a group conversation has several pending requests or an answer response is lost
- **THEN** each action targets only its bound request, controls prevent duplicate submission, and reconciliation restores pending and completed reviews without losing the draft or duplicating entries
