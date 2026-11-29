# Spec Delta

## MODIFIED Requirements

### Requirement: System organizes configuration into tabs
The System page SHALL show System, Server, Workspace and Backends tabs in that order, followed by a tab for each additional top-level configuration section present in the snapshot. System SHALL be the default tab and show the runtime overview with read-only running settings. Each additional configuration tab SHALL start with a short description maintained in the WebUI and use the existing option rows and edit dialog, except the Backends tab, which shows a backend list with the selected backend's settings detail instead of one flat configuration page. The Memory tab SHALL also appear when the server advertises `memory` independently of the configuration snapshot.

#### Scenario: Browse an additional section
- **WHEN** the configuration snapshot includes logging, storage, and disk_skills options
- **THEN** Logging, Storage, and Disk_skills appear after Backends
- **AND** selecting each tab shows its description and configuration rows
- **AND** supported options remain manageable through existing controls

#### Scenario: Use tabs with a keyboard
- **WHEN** the user navigates and activates a tab using the keyboard
- **THEN** the selected tab and its panel are identifiable to assistive technology and focus remains visible

#### Scenario: Capabilities vary by deployment

- **WHEN** the server advertises Memory without configuration support
- **THEN** the Memory tab shows the supported statistics and viewer
- **AND** when only the Memory configuration section is present, the tab shows the settings without making Memory API requests

### Requirement: Backends tab edits startup enablement

When the API returns a backend's `enabled` option, System SHALL show it in that backend's settings detail and offer a labelled boolean switch in its configuration editor when managed editing is available. The option's running value, pending change, and override indicator SHALL use the existing configuration flows. The runtime reason SHALL remain visible alongside the setting whenever the server supplies it.

#### Scenario: Disable a backend through System

- **WHEN** a user opens the editor for an enabled backend, turns the switch off and saves
- **THEN** the UI sends `enabled: false` for the selected ID with the current strong revision
- **AND** the row shows the running value, pending value and restart notice returned by the API

#### Scenario: Re-enable a backend with a runtime reason

- **WHEN** the server exposes an editable `enabled: false` and a disablement reason
- **THEN** the user can stage `enabled: true` for that ID using the switch
- **AND** the running disablement reason stays visible until the startup snapshot changes

#### Scenario: Backend is configured-enabled but unavailable

- **WHEN** a backend has a configured value of `true` and the server reports a failed startup prerequisite
- **THEN** the UI displays the boolean as enabled and also displays the runtime reason

#### Scenario: Managed editing is unavailable

- **WHEN** the server supplies the option but editing is unavailable
- **THEN** System shows its running value without an edit control

## ADDED Requirements

### Requirement: The Backends tab presents a backend list with a settings detail

The Backends tab SHALL show a list of the configured backends on the left and the selected backend's settings in the remaining space. Each list entry SHALL show the backend's name and its enabled state, and the list SHALL scroll and offer filtering so it stays usable with many entries. Selecting an entry SHALL make that backend the selection, and `#/system/backends/<id>` SHALL open this tab with that backend selected.

#### Scenario: Select a backend

- **WHEN** the user selects a backend in the list
- **THEN** the remaining space shows that backend's settings
- **AND** the address is `#/system/backends/<id>` so the selection can be linked and reloaded

#### Scenario: Deep link to a backend

- **WHEN** the user opens `#/system/backends/<id>` for a configured backend
- **THEN** the Backends tab shows the list with that backend selected and its detail loaded

#### Scenario: The route names an unknown backend

- **WHEN** the route names an id that is not in the list
- **THEN** the tab explains that the backend was not found and keeps the list usable

#### Scenario: Nothing is selected

- **WHEN** the Backends tab opens without a selection
- **THEN** the remaining space prompts the user to select a backend and shows no settings

#### Scenario: Many backends

- **WHEN** the entries exceed the available list space
- **THEN** the list scrolls within the tab
- **AND** the filter narrows the visible entries and clearing it restores the full list

#### Scenario: A startup check disables a backend

- **WHEN** a backend is omitted from the runtime backend list and the configuration snapshot includes its startup disablement and settings
- **THEN** the list shows the backend and its detail shows the safe reason and its available settings

### Requirement: The selected backend's detail keeps readiness and model catalog

The selected backend's view SHALL keep the existing readiness check and refreshable available-models catalog with their current behavior, alongside its settings. It SHALL identify the backend by its identifier and kind so the settings rows remain attributable.

#### Scenario: Check and browse models for the selected backend

- **WHEN** a user selects a backend that supports the model catalog
- **THEN** the detail runs the readiness check and shows the catalog with its refresh action and loading, empty and error states as before
- **AND** the settings remain available in the same view

#### Scenario: The backend does not support the catalog

- **WHEN** the server or backend does not advertise catalog support
- **THEN** the detail keeps its readiness check and settings and issues no catalog request

### Requirement: Backend settings are grouped into titled sections

The selected backend's settings SHALL be arranged under titled sections maintained in the WebUI per backend kind, with rarely changed fields in an Advanced section that is collapsed by default. Every field SHALL keep the existing option row presentation and edit dialog, including pending, override and restart behavior.

#### Scenario: Grouped fields

- **WHEN** a backend is selected
- **THEN** its fields appear under the titled sections for its kind in a stable order

#### Scenario: Advanced fields are hidden until expanded

- **WHEN** the detail loads
- **THEN** the Advanced section is collapsed by default and its fields become visible and editable through the existing controls after it is expanded by keyboard or pointer

#### Scenario: A field has no assigned section

- **WHEN** the server returns a field the WebUI has no section for
- **THEN** the field appears in the Advanced section with its existing row and edit control

### Requirement: The Backends tab adds backends of any kind

With managed editing available, the Backends tab SHALL offer an Add action on the list that stages a new backend in one revision-checked write: an unused id, a kind, and that kind's settings. The openrouter kind SHALL be offered only when the server advertises `openrouter-backend`. Validation, conflict and read-only outcomes SHALL use the existing managed editing flows.

#### Scenario: Add a backend

- **WHEN** the operator supplies an unused id, a kind and that kind's settings and confirms
- **THEN** System stages one backend entry with the current managed revision
- **AND** the new backend appears in the list with its pending settings and the restart notice
- **AND** after restart the backend appears in the running backend list

#### Scenario: A credential kind needs a key

- **WHEN** the chosen kind is reflection or openrouter
- **THEN** the form collects a write-only direct API key or an environment variable reference and stages it with the rest of the entry

#### Scenario: An existing backend uses the proposed id

- **WHEN** the proposed id is used by a running or pending backend
- **THEN** System requires a different id and preserves the existing entry

#### Scenario: The settings are invalid

- **WHEN** the server rejects the submission
- **THEN** the form keeps the entered values and reports the problem beside the offending field

#### Scenario: The connected server does not support OpenRouter

- **WHEN** the server does not advertise `openrouter-backend`
- **THEN** the kind picker omits the openrouter kind

### Requirement: The Backends tab removes backends

The list SHALL offer a confirmed Remove action per backend. Confirmation SHALL name the backend and explain that removal stages the backend's managed settings for removal and takes effect after restart. Backends supplied by built-in defaults or configuration files cannot be removed that way; the dialog SHALL say so and keep the enabled switch as the way to disable them. Confirming SHALL stage the removal in one revision-checked write through the existing managed editing flows.

#### Scenario: Remove a backend added through managed settings

- **WHEN** the user confirms removal of a backend whose entry only the managed layer supplies
- **THEN** System stages the removal with the current managed revision
- **AND** the entry shows its pending removals and the restart notice
- **AND** after restart the backend is absent unless a higher-priority source supplies it

#### Scenario: Another source supplies the backend

- **WHEN** built-in defaults or a configuration file supply the backend
- **THEN** the dialog explains that removing its managed settings will not remove the backend and that disabling it is the alternative
- **AND** confirming removes only the managed settings and the backend remains configured from that source

#### Scenario: The user cancels

- **WHEN** the user cancels the confirmation
- **THEN** no removal is staged and the list and detail are unchanged

## REMOVED Requirements

### Requirement: Backends tab groups configuration by backend
**Reason**: Superseded by the list-and-detail layout; configuration is presented per selected backend instead of one page of groups.
**Migration**: Each backend's configuration group becomes that backend's settings detail in the new layout, and the startup disablement reason remains visible there.

### Requirement: Backends tab offers OpenRouter setup before configuration
**Reason**: Subsumed by the generic add action, which covers every kind including openrouter.
**Migration**: The Add action offers the openrouter kind when the server advertises `openrouter-backend`, keeping the same credential staging, masked secrets and id-conflict handling.
