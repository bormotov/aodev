# Spec Delta

## MODIFIED Requirements

### Requirement: Browse and manage agents
On servers advertising `agents`, the Agents screen SHALL present a compact, scrollable list beside the selected agent's settings, using the visual and interaction patterns of Backends and Integrations. On servers advertising `agent-scope`, the list SHALL use the active workspace. It SHALL show each record's name, backend, model or backend default, and archive status. Users SHALL be able to create agents and edit active agents through labelled forms for name, backend, model binding, system prompt, and maximum steps. The list pane SHALL offer Create agent and a labelled filter. The current row SHALL have a visible and accessible selected state. At narrow widths, the panes SHALL stack with the list above the detail. The list filter SHALL match agent names and IDs case-insensitively within loaded pages and communicate that scope. Filtering SHALL preserve the selected detail. Loading more SHALL remain available while filtered whenever a cursor remains, and new results SHALL be filtered with the current query. The Agents screen SHALL use `#/agents/<id>` for the selected agent and SHALL show a selection prompt at `#/agents` when the list has agents and creation is closed. An eligible agent SHALL open by direct link without requiring manual paging. Detail reads SHALL follow capability and workspace eligibility and distinguish missing or ineligible agents from retryable failures.

#### Scenario: Browse and resize on a wide screen
- **WHEN** the user browses a long agent list on a wide screen
- **THEN** the list scrolls within its pane and the selected agent's settings remain alongside it
- **AND** the divider can be adjusted by pointer or keyboard, and the width is remembered independently of Backends and Integrations

#### Scenario: Use Agents at a narrow width
- **WHEN** the user opens an agent at a narrow width in either theme
- **THEN** the list and settings stack, labels remain readable and controls remain usable without horizontal page scrolling

#### Scenario: Browse multiple pages
- **WHEN** the list spans multiple pages
- **THEN** users can load subsequent pages, including archived records, without duplicating records

#### Scenario: Create an agent
- **WHEN** a user submits valid settings with a configured backend
- **THEN** the saved agent appears in the list and becomes selectable in New chat

#### Scenario: Edit an agent's backend and model
- **WHEN** a user switches backends or switches an explicit model to the backend default
- **THEN** the form offers the backend-default option and the resulting backend's explicit model choices
- **AND** the saved agent reflects the chosen backend and model setting

#### Scenario: Save is rejected
- **WHEN** a save fails because of validation or an active name conflict
- **THEN** the form retains the entered values and displays the API problem so the user can correct them

#### Scenario: A match is on a later page
- **WHEN** the loaded rows contain no match but another page is available
- **THEN** the list explains that no loaded agents match and still offers Load more
- **AND** a matching agent on the next page appears once after loading

#### Scenario: Filtering hides the current row
- **WHEN** a filter excludes the selected agent
- **THEN** the detail stays open and clearing the filter restores the row with its selected state

#### Scenario: Select and reopen an agent
- **WHEN** the user selects an eligible agent by pointer or keyboard
- **THEN** the location identifies that agent and the detail shows its settings
- **AND** reload and browser Back and Forward resolve the corresponding selection

#### Scenario: Open an agent beyond the loaded list
- **WHEN** the user follows a link to an eligible agent whose row is on a later page
- **THEN** the detail resolves independently of list pagination
- **AND** the row has the selected state when its page loads

#### Scenario: The selected agent is missing or out of scope
- **WHEN** the ID is missing or is ineligible in the current workspace
- **THEN** the detail explains that the agent is unavailable and the list remains usable
- **AND** the pane shows no settings from an ineligible agent or a previous workspace

#### Scenario: Agent management is unsupported
- **WHEN** a compatible server without `agents` is connected and a user opens an agent detail link
- **THEN** the page explains the missing support and issues no agent API requests

### Requirement: Archive an agent
The Agents screen SHALL ask for confirmation before archiving an active agent, explaining the effect on new and existing conversations. Archived agents SHALL remain visible as read-only records and SHALL be excluded from New chat. The Agents screen SHALL open the existing create and edit forms in the detail pane and show read-only details for archived agents. After a successful create or edit, the pane SHALL remain on the saved agent while it is eligible. Archiving SHALL use the existing confirmation and, on success, show the updated archive status and read-only detail.

#### Scenario: Confirm archival
- **WHEN** the user confirms and the API successfully archives an agent
- **THEN** the row shows the archived state and the agent is no longer selectable for new conversations
- **AND** existing conversations using that agent remain accessible

#### Scenario: Cancel or fail to archive
- **WHEN** the user cancels or the archive request fails
- **THEN** the UI does not mark the row archived based on that action
- **AND** a request failure is displayed to the user

#### Scenario: Create or edit with the list open
- **WHEN** the user saves a new or edited agent
- **THEN** the pane shows the saved agent and the catalog reflects the saved values on its loaded pages
- **AND** a rejected save keeps the draft and displays the API problem in the pane

#### Scenario: Archive the selected agent
- **WHEN** the user confirms archival and the request succeeds
- **THEN** the detail stays on that agent and shows its name, backend, model or backend default and archived status without edit or archive controls
- **AND** a visible row shows the archived status
