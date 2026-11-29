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

A tool-capable turn SHALL resolve its agent's selected integrations once and add the tools and optional managed Skill from each configured connection with usable credentials. Tools SHALL use the ordinary invocation and authorship paths. The Skill SHALL be available through the same on-demand loader as other effective Skills.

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

The WebUI SHALL provide an Integrations settings tab within System for the catalog, endpoint, key, and optional instructions. The tab SHALL provide a Markdown editor that loads the current text and lets the operator create, edit, or clear the integration's instructions there. The agent editor SHALL offer a multi-selection from the available catalog and display configuration status for selected entries.

#### Scenario: An operator connects Exa and enables it for an agent

- **WHEN** the operator saves an Exa key and writes Markdown instructions in System → Integrations, then selects Exa in the agent editor
- **THEN** reopening the tab and the agent editor shows the saved instructions, credential presence, and selection
- **AND** the key field is empty on reopening
