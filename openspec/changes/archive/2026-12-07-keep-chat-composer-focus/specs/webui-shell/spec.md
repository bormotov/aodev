# Spec Delta

## MODIFIED Requirements

### Requirement: Accessible page navigation
The shell SHALL provide navigation, banner and main landmarks, a skip link, keyboard-operable navigation and visible focus styles. Route changes SHALL move focus to the page title, except that landing on a session SHALL focus its composer. Route-change focus SHALL be applied before the destination is painted, so a keystroke typed as the destination appears is delivered to the focused control.

#### Scenario: Navigate to System
- **WHEN** a user navigates to System
- **THEN** focus moves to the System page title

#### Scenario: Type as a session opens
- **WHEN** a user starts typing a prompt as a session destination appears
- **THEN** the session composer already holds focus
- **AND** the first typed character appears in the composer
