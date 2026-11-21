# Spec Delta

## ADDED Requirements

### Requirement: System organizes configuration into tabs
The System page SHALL show System, Server, Workspace and Backends tabs in that order, followed by a tab for each additional top-level configuration section present in the snapshot. System SHALL be the default tab and retain the runtime overview. Each configuration tab SHALL start with a short description maintained in the WebUI and use the existing option rows and edit dialog.

#### Scenario: Browse an additional section
- **WHEN** the configuration snapshot includes logging and storage options
- **THEN** Logging and Storage appear after Backends
- **AND** selecting Logging shows its description and only its configuration rows

#### Scenario: Use tabs with a keyboard
- **WHEN** the user navigates and activates a tab using the keyboard
- **THEN** the selected tab and its panel are identifiable to assistive technology and focus remains visible

### Requirement: System explains how configuration is read
The System tab SHALL display the server's startup source list from lowest to highest priority with each available location and whether startup read the file or applied the layer. It SHALL show the managed file path when supplied and explain that the system rewrites the file, each later source overrides earlier sources for the options it sets, and environment and CLI values are excluded from managed saves.

#### Scenario: Inspect startup sources
- **WHEN** the source list includes an unread managed file and multiple explicit files
- **THEN** the list preserves server order and shows each file's path and read status, including the intended path of the unread managed file

#### Scenario: Source history is unavailable
- **WHEN** a supported configuration sources request fails
- **THEN** System reports that source history is unavailable and continues to show available runtime information and settings

### Requirement: Backends tab groups configuration by backend
The Backends tab SHALL show one configuration group per backend ID represented in the available configuration options or runtime metadata. Each group SHALL render its options as existing option rows. When the server reports a platform or prerequisite disablement, the group SHALL display its safe reason as text.

#### Scenario: A startup check disables a backend
- **WHEN** a backend is omitted from the runtime backend list and the configuration snapshot includes its startup disablement and settings
- **THEN** the Backends tab shows the backend, its reason and its available settings

### Requirement: System tabs show configuration change indicators
A configuration tab SHALL show a visible indicator with an accessible status when any of its options is pending or shown as overridden. The restart notice SHALL appear above the tab list and count pending options across all sections.

#### Scenario: An inactive tab has a pending removal
- **WHEN** the user views System and Workspace has a pending removal
- **THEN** Workspace is marked and the restart notice counts the removal

#### Scenario: An inactive tab has an overridden option
- **WHEN** an option is shown as overridden after a save or reload
- **THEN** its tab is marked even while another tab is selected

### Requirement: System offers Refresh in the page header
System SHALL offer Refresh as an icon button on the right side of the page header with an accessible name and a tooltip available on focus and hover.

#### Scenario: Refresh a configuration tab
- **WHEN** the user activates Refresh while viewing a configuration tab
- **THEN** System reloads its supported data, including configuration and startup sources, while keeping the selected tab if available

## MODIFIED Requirements

### Requirement: System shows effective configuration options
System SHALL display the configuration options returned by a server advertising `system-configuration` in their corresponding tabs. Each row SHALL show the option name, running value and source badge. Backend options SHALL identify their backend. The UI SHALL preserve API masking and render values as text.

#### Scenario: Display a configuration snapshot
- **WHEN** the response contains options from `default`, `managed`, `config:<path>`, `env` and `cli`
- **THEN** each row shows the corresponding badge using `config` for an explicit file and provides its path as source detail
- **AND** the user can distinguish options with the same key on different backends

#### Scenario: Server does not advertise configuration reads
- **WHEN** System opens on a compatible server without `system-configuration`
- **THEN** it displays its existing service information without requesting the configuration snapshot or source history
