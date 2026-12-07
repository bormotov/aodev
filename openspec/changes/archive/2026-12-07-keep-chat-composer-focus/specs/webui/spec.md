# Spec Delta

## ADDED Requirements

### Requirement: Keep the chat composer ready for typing
While an active turn disables the composer, the composer SHALL regain keyboard focus when it becomes editable again, unless another control already holds focus, so the next typed character is accepted.

#### Scenario: Resume typing after a turn
- **WHEN** an active turn ends and the composer becomes editable with no other control holding focus
- **THEN** focus moves to the composer
- **AND** the first typed character appears in the composer

#### Scenario: Keep focus on another control
- **WHEN** a turn ends while the user has focused another control
- **THEN** focus stays on that control
- **AND** the composer does not take focus from it
