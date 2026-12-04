# Spec Delta

## MODIFIED Requirements

### Requirement: The WebUI manages integrations and agent selections

The WebUI SHALL provide an Integrations settings tab within System with a selectable catalog and a detail pane for the chosen integration. The detail SHALL offer endpoint and write-only key controls and a Markdown editor that loads the current text and lets the operator create, edit, or clear the integration's instructions. The agent editor SHALL offer a multi-selection from the available catalog and display configuration status for selected entries.

#### Scenario: An operator connects Exa and enables it for an agent

- **WHEN** the operator selects Exa, saves its key and writes Markdown instructions in System → Integrations, then selects Exa in the agent editor
- **THEN** selecting Exa again in System shows the saved instructions and credential presence, and reopening the agent editor shows Exa selected
- **AND** the key field is empty on reopening

## ADDED Requirements

### Requirement: The Integrations catalog provides list and detail navigation

The tab SHALL show a scrollable, keyboard-operable list with each integration's name and configuration status. It SHALL mark the active row and display only the selected integration's form. The list SHALL sit to the left of the detail on wide screens and above it on narrow screens. The list SHALL support a case-insensitive name and ID filter.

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
