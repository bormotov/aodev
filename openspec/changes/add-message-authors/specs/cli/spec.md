# Spec Delta

## ADDED Requirements

### Requirement: Session views and exports expose message authors

Human-readable session views and Markdown exports SHALL identify the author of each message by a known label or by kind and id. JSON session views and exports SHALL include the author identity in each message and preserve its role and other existing fields.

#### Scenario: Inspect a tool result

- **WHEN** a user views a session that contains a tool result
- **THEN** the result identifies its author and the text view retains the reply-to-call reference

#### Scenario: Export authored history

- **WHEN** a user exports a session
- **THEN** JSON includes the author of each message and Markdown identifies each message's author
