# Spec Delta

## MODIFIED Requirements

### Requirement: Context equivalence
Outside groups eligible for group chat rules, membership and attribution SHALL leave model input unchanged for the same history, configuration, runtime inputs and role selections.

#### Scenario: Resume after migration
- **WHEN** a chat with role grants, compacted history and linked tool results resumes with otherwise identical inputs
- **THEN** ordered prompt roles, content, call IDs, available tools and inference settings match their pre-migration values without added participant metadata

#### Scenario: Eligible group
- **WHEN** an eligible group resumes after the feature is enabled
- **THEN** each acting participant receives the group rules and message audiences while retaining its own tool exchanges and grants
