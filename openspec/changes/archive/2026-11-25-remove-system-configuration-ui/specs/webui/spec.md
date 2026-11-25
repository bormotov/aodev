# Spec Delta

## ADDED Requirements

### Requirement: System overview shows running settings
When the server advertises `system-configuration` and returns a snapshot, the first System tab SHALL show its effective running values in a read-only view grouped by configuration section. Backend options SHALL identify their backend. The view SHALL render values as text and preserve API masking. Pending values and edit controls SHALL be confined to the configuration management tabs.

#### Scenario: Inspect settings with a staged change
- **WHEN** a user opens the first System tab and the snapshot contains an option with different running and pending values
- **THEN** the settings overview displays the running value without showing the pending value or offering an editor
- **AND** the corresponding management tab continues to show the running and pending values with its existing editing behavior

#### Scenario: Configuration reads are unsupported
- **WHEN** System opens on a server without `system-configuration`
- **THEN** the overview continues to display supported service information and inventory without requesting a configuration snapshot

## MODIFIED Requirements

### Requirement: System displays service inventory
System SHALL display the inventory of components supplied by the API, including storage type and details, memory, tools with availability, and existing API capabilities. Configuration filename, source, and contents in the inventory response SHALL NOT be displayed.

#### Scenario: Running service with configuration and tools
- **WHEN** the authenticated inventory includes configuration data, SQLite storage, and available and unavailable tools
- **THEN** System shows the storage path and each tool with its availability
- **AND** it does not show the configuration filename, source, or contents

#### Scenario: Inventory unsupported
- **WHEN** a compatible server does not support inventory
- **THEN** System shows the existing information and indicates inventory is unavailable

### Requirement: System organizes configuration into tabs
The System page SHALL show System, Server, Workspace and Backends tabs in that order, followed by a tab for each additional top-level configuration section present in the snapshot. System SHALL be the default tab and show the runtime overview with read-only running settings. Each additional configuration tab SHALL start with a short description maintained in the WebUI and use the existing option rows and edit dialog.

#### Scenario: Browse an additional section
- **WHEN** the configuration snapshot includes logging, storage, and disk_skills options
- **THEN** Logging, Storage, and Disk_skills appear after Backends
- **AND** selecting each tab shows its description and configuration rows
- **AND** supported options remain manageable through existing controls

#### Scenario: Use tabs with a keyboard
- **WHEN** the user navigates and activates a tab using the keyboard
- **THEN** the selected tab and its panel are identifiable to assistive technology and focus remains visible
