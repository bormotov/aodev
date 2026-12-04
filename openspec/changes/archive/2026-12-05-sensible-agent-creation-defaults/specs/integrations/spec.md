# Spec Delta

## ADDED Requirements

### Requirement: Agent creation preselects catalog integrations

On servers advertising integrations, the WebUI SHALL preselect every catalog integration in a new agent draft regardless of configuration status. The user SHALL be able to change the selection before saving. Catalog refreshes and changes to the agent's workspace scope SHALL preserve manual choices. The edit form SHALL initialize from the saved integration IDs.

#### Scenario: Create an agent with configured and unconfigured catalog entries

- **WHEN** an integration catalog with configured and unconfigured entries loads in a new agent draft
- **THEN** every entry is checked and displays its configuration status
- **AND** saving submits the remaining checked IDs through the existing create field
- **AND** the existing turn-time readiness checks govern what the selected integrations contribute

#### Scenario: Keep a manually excluded integration unchecked

- **WHEN** the user unchecks an integration and changes workspace scope or retries the catalog request
- **THEN** the integration remains unchecked

#### Scenario: Resolve integration defaults before creating an agent

- **WHEN** the initial integration catalog request is still loading
- **THEN** the create form shows loading and waits to save until that request finishes
- **WHEN** the request fails
- **THEN** the form identifies the incomplete defaults, retains the draft, and allows retry or saving with the selections already shown

#### Scenario: Edit an agent with a saved subset

- **WHEN** the user opens an existing agent and its integration catalog loads or refreshes
- **THEN** the form preserves the saved selection until the user changes it
- **AND** saving unrelated changes omits the integration selection field

### Requirement: Agent forms offer bulk integration selection

The Agent create and edit forms SHALL provide keyboard-operable Select all and Clear controls for integrations. Select all SHALL add every catalog integration once and preserve retained selection order. Clear SHALL remove every selected integration. Both actions SHALL count as manual choices in a create draft.

#### Scenario: Change integration selections in bulk

- **WHEN** the user activates Select all
- **THEN** every catalog integration is selected and the Skill selection is unaffected
- **WHEN** the user activates Clear
- **THEN** all integrations are deselected, including any unavailable saved entry
- **AND** saving an edited agent with selections cleared submits an explicit empty list
