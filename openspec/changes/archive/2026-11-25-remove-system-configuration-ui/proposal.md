# Proposal

## Why

The System overview displays the text of the startup configuration file. Users need a direct view of the effective settings of the running service and continued access to the editors for managing its configuration.

## What Changes

- Remove the inventory block that displays the startup configuration file.
- Show effective running settings as read-only information on the first System tab alongside service details, runtime inventory, backend checks, and startup source history.
- Keep configuration management in Server, Workspace, Backends, Disk_skills, Logging, Storage, and other tabs provided by the configuration snapshot. These tabs retain their editors and display staged changes.

## Capabilities

### New Capabilities

### Modified Capabilities
- `webui`: Show effective running settings on the first System tab and remove the startup file display from the inventory.

## Impact

- Affects the System overview and its WebUI tests. Both views use the existing configuration snapshot API.
