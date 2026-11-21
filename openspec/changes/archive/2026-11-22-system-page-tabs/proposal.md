# Proposal

## Why

The System page puts runtime information and every configuration option in one long view. As configuration grows, section tabs make settings easier to find and give each section room for a short description.

## What Changes

- Add System, Server, Workspace and Backends tabs in that order, followed by a tab for each additional configuration section. Each configuration tab starts with a short description and uses the existing option rows and edit dialog.
- Keep the existing runtime overview on the default System tab. Add the ordered startup sources, their locations and read or applied status, and the managed file path. Explain that later sources override earlier ones when they set a value, environment and CLI values are excluded from managed saves, and the system rewrites the managed file.
- Group Backends configuration by backend ID and show the server-reported reason when a platform or prerequisite check disables a backend.
- Put the selected tab in the System route's hash so a link opens the same tab after reload. Keep the restart notice above the tabs and mark tabs with pending or overridden options.
- Move Refresh to the right side of the page header as an icon button with a tooltip and accessible name.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains the tabbed System layout, startup source explanation, backend configuration groups, tab indicators and Refresh action.
- `webui-shell` extends the shared hash routes to address System tabs.

## Impact

The change affects the WebUI System feature, shared hash routing, interface copy and WebUI tests. It uses the existing configuration reads and write flow. API changes, backend enablement switching, API-supplied option metadata, list/select editors, and adding or removing backends are outside this change. Section descriptions are maintained in the WebUI.
