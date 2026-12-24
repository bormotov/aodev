# session-branching Specification

## Purpose

Let a user continue a conversation independently from the current input point while preserving the source conversation and its pending input.

## Requirements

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

### Requirement: Independent session with a fixed prefix
A branch SHALL identify its parent and fixed inclusive history boundary. Transcript reads and model context SHALL respect that boundary through nested branches and compaction. Each branch SHALL start an independent agent instance with its own execution identities, queue and capacity. Existing authorization SHALL apply to inherited history and project resources.

#### Scenario: Parent continues after branching
- **WHEN** the parent appends messages or receives a delegated result after the boundary
- **THEN** branch reads and generation exclude those later records, and pending work remains owned by the parent

#### Scenario: Branch of a branch
- **WHEN** a user branches again
- **THEN** the new transcript contains the visible prefixes in order exactly once plus its own input, independent of branch depth

### Requirement: Branch-local structured answer
A branch submission against a current structured request SHALL validate the complete answer and intended user, bind continuation to a fresh branch turn, and record the first local message as the tool result linked to the inherited call. The source turn and its pending request SHALL remain independently answerable.

#### Scenario: Two answers to the same question
- **WHEN** the user chooses B in a new session and then A in the source
- **THEN** each turn resumes once with its own linked answer and no already-completed tool action is replayed

#### Scenario: A question pauses a tool batch
- **WHEN** a completion includes a completed tool call, an `ask_user` call and calls that have yet to run
- **THEN** the pause preserves the completed results, ordered remaining calls and original step budget
- **AND** an accepted answer resumes the remaining calls in that session before the next model completion, including after restart before execution

#### Scenario: Invalid or stale form
- **WHEN** a new branch submission references an answered request or fails answer validation
- **THEN** the operation creates no branch, partial result or resumed turn

### Requirement: Atomic retryable submission
Branch creation, boundary capture and acceptance of the first local input SHALL have a single durable outcome. Retrying the same authorized operation SHALL return the original branch and turn. Reuse of its identity with a different payload SHALL fail.

#### Scenario: Lost response
- **WHEN** the client retries after successful commit and a lost response
- **THEN** it opens the same branch with one accepted input, while a distinct intentional submission at an eligible point can create another branch
