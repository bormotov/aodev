# Spec Delta

## MODIFIED Requirements

### Requirement: Hash routes
The UI SHALL resolve `#/`, `#/new`, `#/sessions/<id>`, `#/agents`, `#/skills`, `#/projects`, `#/system`, `#/system#<tab>`, `#/system/backends/<id>` and `#/system/integrations/<id>` through a shared route table as well as `#/change-plans` and `#/change-plans/<id>`, and render unknown routes inside the authenticated shell. Reloading a route SHALL retain that destination. The legacy `#/integrations` route SHALL replace its history entry with `#/system#integrations`. A System route with an unknown or unavailable tab SHALL display the default System tab.

#### Scenario: Unknown route
- **WHEN** an authenticated user opens an unrecognized hash route
- **THEN** a page-not-found view appears inside the shell

#### Scenario: Open or reload Agents
- **WHEN** an authenticated user opens or reloads `#/agents`
- **THEN** the Agents page opens inside the authenticated shell

#### Scenario: Open or reload a tab link
- **WHEN** a user opens or reloads `#/system#backends`
- **THEN** the WebUI shows the Backends tab as selected

#### Scenario: Navigate between tabs
- **WHEN** a user selects Server, then Backends, then uses browser Back and Forward
- **THEN** the URL and visible tab follow each history entry

#### Scenario: Open a tab for a section absent from the snapshot
- **WHEN** a user opens a System link to an additional section that is absent
- **THEN** the System tab is selected and the runtime overview remains available

#### Scenario: Open or reload Skills
- **WHEN** an authenticated user opens or reloads `#/skills`
- **THEN** the Skills page or capability-unavailable state opens inside the authenticated shell

#### Scenario: Open or reload Projects

- **WHEN** an authenticated user opens or reloads `#/projects`
- **THEN** the Projects page opens inside the shell if an active workspace supports projects
- **AND** otherwise the shell shows a project-unavailable state and the UI issues no project requests

#### Scenario: Open an existing Integrations bookmark
- **WHEN** an authenticated user opens `#/integrations`
- **THEN** the browser shows `#/system#integrations` and System opens with Integrations selected if available
- **AND** Back returns to the preceding history entry

#### Scenario: Open or reload an applied plan detail
- **WHEN** an authenticated user opens or reloads `#/change-plans/<id>`
- **THEN** a supporting server's applied plan detail or its error state opens inside the shell
- **AND** on a server without enhanced plan review the shell shows an unavailable state and issues no plan request

#### Scenario: Navigate between integration details
- **WHEN** an authenticated operator on a supporting server selects Exa from the Integrations list and then selects Tavily
- **THEN** the address follows each selection as `#/system/integrations/<id>`
- **AND** Back restores Exa, Forward restores Tavily, and reloading either detail URL opens System → Integrations with the addressed entry selected
