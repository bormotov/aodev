# Spec Delta

## ADDED Requirements

### Requirement: Mentionable group names
New groups SHALL require each trimmed display name to start with a Unicode letter or decimal digit and contain only letters, decimal digits, combining marks, underscores and hyphens within the existing length limit. Names SHALL exclude user and all after case folding. Existing uniqueness rules apply.

#### Scenario: Invalid member
- **WHEN** any name is "Lead Reviewer", " User " or "ALL" during group creation
- **THEN** creation fails atomically

#### Scenario: International names
- **WHEN** eligible agents use "Аня" and "Dev_2-B"
- **THEN** both names can be used directly after @

### Requirement: Group eligibility
On supporting servers mentions_enabled SHALL be derived as true for groups of two or more agents when every name satisfies the mention rules. It SHALL be false otherwise. Group rules apply to every group; mention syntax applies only when mentions_enabled is true. Incompatible groups and single-agent sessions SHALL retain prior selection and presentation without renaming participants or interpreting mentions.

#### Scenario: Reopen an incompatible chat
- **WHEN** a group contains "Lead Reviewer" and "Jo"
- **THEN** even @Jo remains plain text and the ordinary selection applies

#### Scenario: Reopen a compatible chat
- **WHEN** a pre-upgrade group contains only Sam and Jo
- **THEN** the next mention-enabled send can address either without recreating the chat
