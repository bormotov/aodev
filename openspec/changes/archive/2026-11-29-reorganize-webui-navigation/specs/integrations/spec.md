# Spec Delta

## MODIFIED Requirements

### Requirement: The WebUI manages integrations and agent selections

The WebUI SHALL provide an Integrations settings tab within System for the catalog, endpoint, key, and optional instructions. The tab SHALL provide a Markdown editor that loads the current text and lets the operator create, edit, or clear the integration's instructions there. The agent editor SHALL offer a multi-selection from the available catalog and display configuration status for selected entries.

#### Scenario: An operator connects Exa and enables it for an agent

- **WHEN** the operator saves an Exa key and writes Markdown instructions in System → Integrations, then selects Exa in the agent editor
- **THEN** reopening the tab and the agent editor shows the saved instructions, credential presence, and selection
- **AND** the key field is empty on reopening
