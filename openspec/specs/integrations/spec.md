# Integrations Specification

## Purpose

Lets operators configure external API connections and select which connections contribute tools and instructions to an agent.

## Requirements

### Requirement: Operators manage connections from an integrations catalog

Supporting servers SHALL advertise an `integrations` capability and expose authenticated list, detail, and update operations for their built-in integrations. Each entry SHALL have an opaque ID, display name, endpoint, optional managed Skill reference, and configuration status. Connection settings SHALL persist across restarts.

#### Scenario: A connection is available to configure

- **WHEN** an operator opens the integrations catalog before configuring credentials
- **THEN** the catalog includes the integration and its default endpoint and indicates that an API key is required

#### Scenario: An operator edits the connection

- **WHEN** an operator sets a valid HTTPS endpoint and attaches an existing managed Skill, and then restarts the server
- **THEN** the connection retains the endpoint and Skill reference
- **AND** the operator can clear the Skill reference independently of the credential

#### Scenario: The connection patch is invalid

- **WHEN** an operator submits an invalid endpoint or an unknown Skill reference together with a new key
- **THEN** the server rejects the entire update and preserves the prior configuration and credential

### Requirement: Operators can manage the integration Skill body

An authenticated integration detail read SHALL return the linked managed Skill's current Markdown body, or null when detached. An integration update with a nonblank body SHALL create and link a managed Skill if needed or edit the linked record in place. A blank or null body SHALL detach the Skill. Omission SHALL preserve the existing behavior of updates by Skill ID. Skill and connection changes SHALL commit atomically.

#### Scenario: An operator writes instructions for the first time

- **WHEN** an operator saves a valid Markdown body for an integration with no linked Skill
- **THEN** the integration references a new managed Skill and detail reads return the saved body across restarts

#### Scenario: An operator edits existing instructions

- **WHEN** an operator saves a different Markdown body for an integration with a linked Skill
- **THEN** the update keeps the same Skill ID and changes the body visible to all users of that record

#### Scenario: An operator clears instructions

- **WHEN** an operator sends a blank or null Skill body
- **THEN** the integration detaches the Skill and the existing managed record stays available in Skills

#### Scenario: The instruction update is invalid

- **WHEN** a patch submits both a Skill body and a Skill ID, an invalid body, or an invalid connection setting alongside a body change
- **THEN** the update fails and preserves the previous Skill, link, and connection settings

### Requirement: Integration API keys are write-only

An operator SHALL be able to set, replace, and clear an API key through the API and WebUI. Credential presence SHALL be reportable. The server SHALL keep keys in protected storage and exclude them from API responses, logs, events, configuration exports, and model input.

#### Scenario: An operator rotates a key

- **WHEN** an operator replaces a key and later reads the connection settings
- **THEN** the settings show credential presence without disclosing the key
- **AND** subsequent turns use the replacement key

#### Scenario: The destination origin changes

- **WHEN** an operator changes the endpoint to a different origin without submitting a key in the same update
- **THEN** the old key is cleared in the same update
- **AND** the connection requires a key before it contributes tools or Skills

#### Scenario: The key is omitted or explicitly cleared

- **WHEN** an operator makes an edit on the same origin with the key omitted
- **THEN** the key is preserved
- **AND** an explicit null clears it

### Requirement: Selected ready integrations contribute to a turn

A tool-capable turn SHALL resolve its agent's selected integrations once and add the tools and optional managed Skill from each ready connection (usable native credentials or successful MCP discovery with any required authorization). Tools SHALL use the ordinary invocation and authorship paths. The Skill SHALL be available through the same on-demand loader as other effective Skills.

#### Scenario: No connection needed

- **WHEN** an MCP connection is unselected or the backend has no tool support
- **THEN** preparing the turn neither connects to it nor loads its integration Skill

#### Scenario: Agents select different integrations

- **WHEN** one agent selects a ready integration and a second agent does not
- **THEN** only the first agent can invoke its tools and load its integration Skill through the integration selection

#### Scenario: A connection becomes unavailable

- **WHEN** a key is cleared or becomes unreadable for a selected connection
- **THEN** future turns omit its tools and its integration Skill while the agent retains the selection
- **AND** the connection status indicates that configuration needs attention

#### Scenario: A connection changes during a turn

- **WHEN** an operator changes an integration, its linked Skill, or the agent's selection during a running turn
- **THEN** the running turn uses its captured settings and the next turn resolves the current settings

#### Scenario: A backend has no tool support

- **WHEN** an agent selects a ready integration and its backend has no tool support
- **THEN** the integration contributes neither tools nor a Skill loaded through a tool

#### Scenario: A Skill is selected through multiple sources

- **WHEN** an integration and a direct attachment or second integration contribute Skills with the same name
- **THEN** the turn exposes the name once, preferring the effective direct attachment and otherwise using the first contribution in agent selection order

### Requirement: The WebUI manages integrations and agent selections

The WebUI SHALL provide an Integrations settings tab within System with a selectable catalog and a detail pane for the chosen integration. The native detail SHALL offer endpoint and write-only key controls and a Markdown editor that loads the current text and lets the operator create, edit, or clear the integration's instructions. MCP detail SHALL offer transport settings, tool inspection and the same Skill editor. The agent editor SHALL offer a multi-selection from the available catalog and display configuration status for selected entries.

#### Scenario: An operator connects Exa and enables it for an agent

- **WHEN** the operator selects Exa, saves its key and writes Markdown instructions in System → Integrations, then selects Exa in the agent editor
- **THEN** selecting Exa again in System shows the saved instructions and credential presence, and reopening the agent editor shows Exa selected
- **AND** the key field is empty on reopening

### Requirement: The Integrations catalog provides list and detail navigation

On MCP-capable servers the tab SHALL group Native and MCP entries using the Skills navigation pattern. It SHALL show a scrollable, keyboard-operable list with each integration's name and configuration status. It SHALL mark the active row and display only the selected integration's form. The list SHALL sit to the left of the detail on wide screens and above it on narrow screens. The list SHALL support a case-insensitive name and ID filter.

#### Scenario: Filter grouped connections

- **WHEN** an operator filters a mixed catalog by a matching name in both groups
- **THEN** each matching connection appears under its own accessible heading and keeps its own selection URL

#### Scenario: Browse the catalog before selecting

- **WHEN** the operator opens System → Integrations without an integration ID and the catalog loads with entries
- **THEN** the tab lists the entries and prompts for a selection
- **AND** it displays no settings form

#### Scenario: Switch between integrations

- **WHEN** the operator selects Exa and then follows the Tavily list link
- **THEN** Tavily becomes the active row and the form shows its own endpoint, instructions, and credential status
- **AND** the form opens with an empty key input and no values from Exa's unsaved draft
- **AND** reopening Exa loads its saved settings

#### Scenario: Filter the list

- **WHEN** the operator enters a filter that hides the selected entry
- **THEN** the list shows only matching entries or a no-matches message
- **AND** the selected form stays open and clearing the filter restores all entries

### Requirement: The Integrations catalog reports loading and save outcomes

The tab SHALL distinguish loading, empty, and failed catalog requests and offer retry on failure. After a successful save, the detail and list SHALL reflect the returned settings and status for the saved integration. A failed save SHALL show the problem and allow correction in the same form.

#### Scenario: The catalog is empty

- **WHEN** the catalog contains no entries
- **THEN** the tab reports that no integrations are available

#### Scenario: The catalog request fails

- **WHEN** the catalog request fails
- **THEN** the tab explains the failure and offers retry

#### Scenario: The selected integration is absent

- **WHEN** the URL names an integration absent from the successfully loaded catalog
- **THEN** the tab reports that the integration was not found and keeps the list available

#### Scenario: Update credential status

- **WHEN** the operator successfully sets or clears the selected integration's key
- **THEN** the row and the detail display the returned status, the detail shows the saved outcome, and the key input is empty
- **AND** the selection stays on the same integration unless the operator navigates away

#### Scenario: Save finishes after the selection changes

- **WHEN** the operator switches integrations while a save is pending
- **THEN** the result applies to the integration submitted by the operator and leaves the open form and selection on the other integration

### Requirement: Agent creation preselects catalog integrations

On servers advertising integrations, the WebUI SHALL preselect every native integration in a new agent draft regardless of configuration status. MCP entries SHALL start unchecked unless explicitly enabled by the chosen role. The user SHALL be able to change the selection before saving. Catalog refreshes and changes to the agent's workspace scope SHALL preserve manual choices. The edit form SHALL initialize from the saved integration IDs.

#### Scenario: Create an agent with configured and unconfigured catalog entries

- **WHEN** an integration catalog with configured and unconfigured entries loads in a new agent draft
- **THEN** every native entry is checked and displays its configuration status
- **AND** saving submits the remaining checked IDs through the existing create field
- **AND** the existing turn-time readiness checks govern what the selected integrations contribute

#### Scenario: Add an MCP connection

- **WHEN** a fresh agent draft without a role loads a ready MCP connection
- **THEN** the entry is visible and unchecked until explicitly selected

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
