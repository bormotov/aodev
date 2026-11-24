# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers qualified Skill attachments

The HTTP-only suite SHALL gate qualified attachment checks on `skill-references` and validate new response fields against the shared schemas. It SHALL exercise canonical managed paths, reference order, legacy ID projection, and atomic rejection of malformed or unknown selections.

#### Scenario: Create, rename, and detach

- **WHEN** the suite creates two managed Skills and attaches their returned paths to an agent, renames one Skill, and then clears the agent's references
- **THEN** the agent returns the paths in attachment order, the renamed path still identifies the same managed record, and clearing the list also clears the managed ID projection

#### Scenario: Invalid writes preserve an existing agent

- **WHEN** the suite submits duplicate, malformed, mixed-field, or unknown references together with an agent name change
- **THEN** it verifies the documented problem status and code and that both the agent name and references stay intact

#### Scenario: Legacy client continues to work

- **WHEN** a client on a supporting server creates and edits an agent using only `skill_ids`
- **THEN** the server accepts valid legacy requests and returns compatible managed IDs
