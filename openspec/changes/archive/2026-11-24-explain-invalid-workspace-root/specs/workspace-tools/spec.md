# Spec Delta

## ADDED Requirements

### Requirement: Invalid workspace root errors explain how to recover
When the configured workspace root is invalid, startup diagnostics SHALL include the configured path and explain how to correct or disable the setting.

#### Scenario: Configured workspace directory was removed
- **WHEN** the effective `[workspace].root` points to a missing directory
- **THEN** the configuration error identifies the configured path and tells the operator to create it, update `workspace.root`, or remove that setting to disable workspace tools

#### Scenario: Configured workspace path is relative or a file
- **WHEN** the effective `[workspace].root` is relative or points to a file
- **THEN** the configuration error identifies the invalid value and states that an existing absolute directory is required

#### Scenario: Workspace editing is enabled on a read-only root
- **WHEN** `edit_enabled` or `write_enabled` is enabled and the workspace root is not writable by the service account
- **THEN** startup reports the root path, the required write access, and the setting or permission to check
