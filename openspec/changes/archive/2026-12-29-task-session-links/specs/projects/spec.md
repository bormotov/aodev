## ADDED Requirements

### Requirement: Historical task links survive reassignment

Moving or detaching a session SHALL preserve all task associations, origin events and identifiers in both directions. Each card SHALL retain its owning project. Navigation SHALL resolve historical destinations independently of current session membership under existing access checks. Links SHALL grant no additional access or agent context.

#### Scenario: Move twice and detach

- **WHEN** a chat linked to A's task moves to B, gains a link to B's task and later becomes projectless
- **THEN** both task links open the correct original projects and each card still opens the same conversation after reload
- **AND** neither move modifies run history or duplicates links

#### Scenario: Navigate across projects

- **WHEN** a user opens A's linked task from a session now in B
- **THEN** the full board in A focuses the task and Back returns to the session in B
- **AND** the chat's compact panel and agent tools remain scoped to B

#### Scenario: Destination unavailable

- **WHEN** an owning board is disabled or a destination has been removed or is inaccessible
- **THEN** the system offers no active link to an unrelated replacement and exposes no inaccessible live content
- **AND** disabling and re-enabling a board preserves its historical links
