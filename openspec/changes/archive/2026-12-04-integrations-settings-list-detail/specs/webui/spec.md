# Spec Delta

## MODIFIED Requirements

### Requirement: System organizes configuration into tabs
The System page SHALL show System, Server, Workspace and Backends tabs in that order and a tab for each additional top-level configuration section present in the snapshot. When the server advertises `integrations`, the System page SHALL show Integrations immediately after Backends, independently of the configuration snapshot. When both Integrations and Memory are visible, Memory SHALL immediately follow Integrations. System SHALL be the default tab and show the runtime overview with read-only running settings. Each additional configuration tab SHALL start with a short description maintained in the WebUI and use the existing option rows and edit dialog, except the Backends tab, which shows a backend list with the selected backend's settings detail instead of one flat configuration page. Integrations SHALL display its catalog and the dedicated settings editor for the selected entry. The Memory tab SHALL also appear when the server advertises `memory` independently of the configuration snapshot.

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

#### Scenario: Open Integrations from System
- **WHEN** the server advertises integrations and Memory is visible
- **THEN** Backends, Integrations, and Memory appear consecutively in that order
- **AND** selecting Integrations opens the catalog within System at `#/system#integrations`

#### Scenario: Integrations without configuration support
- **WHEN** the server advertises integrations without system configuration support
- **THEN** Integrations appears immediately after Backends and its catalog and selected editor can be used

#### Scenario: Unavailable Integrations tab
- **WHEN** the server does not advertise integrations and the user opens `#/system#integrations` or `#/system/integrations/<id>`
- **THEN** the default System tab is selected, the Integrations tab is hidden, and no integration catalog request is sent
