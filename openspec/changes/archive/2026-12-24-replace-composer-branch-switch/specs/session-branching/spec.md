# Spec Delta

## MODIFIED Requirements

### Requirement: Branch on the next interactive submission
With session branching advertised, the WebUI SHALL place a secondary Send in new branch button immediately right of primary Send in the composer input row and remove the composer destination switch. Only explicit activation of the branch button SHALL branch composer text. The complete ask_user form SHALL retain its initially unchecked “New session” control. Success SHALL open the resulting branch. Ordinary submission SHALL retain existing behavior.

#### Scenario: Follow two written suggestions
- **WHEN** the user sends “Develop B” in a new session after an assistant offered A and B
- **THEN** both sessions show the suggestions, only the branch contains the new user message and its subsequent reply, and the source still accepts “Develop A”

#### Scenario: Branch eligibility
- **WHEN** the source is running without an eligible interactive input point or the client requests a past boundary
- **THEN** branch submission is rejected without creating a session

#### Scenario: Choose the destination once
- **WHEN** the user clicks the fork arrow or activates its focused button with Enter or Space
- **THEN** the WebUI submits the draft once as literal branch text and opens the branch on acceptance
- **AND** both buttons have distinct accessible names and show their respective actions on hover or focus

#### Scenario: Default submission
- **WHEN** the user activates Send or submits with Enter in the text field
- **THEN** the current session handles the submission, including supported commands
- **AND** Shift+Enter still inserts a newline

#### Scenario: Unavailable actions
- **WHEN** the server omits session-branching
- **THEN** the composer offers no branch action

#### Scenario: Prevent duplicate or empty submissions
- **WHEN** the draft is blank or either submission is pending
- **THEN** neither send action can submit

#### Scenario: Running turn
- **WHEN** the composer shows Stop during a turn
- **THEN** neither send button is present

#### Scenario: Failed branch
- **WHEN** the branch submission fails
- **THEN** the source stays open with the draft and error, without an automatic ordinary send or a lasting branch mode
