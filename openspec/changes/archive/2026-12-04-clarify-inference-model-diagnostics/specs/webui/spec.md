# WebUI delta

## MODIFIED Requirements

### Requirement: System presents backends compactly

System SHALL show configured backends in compact rows with their identifier, kind and configured model when present, a link to backend details, and an accessible readiness check with status and detail. Rows SHALL remain usable at narrow widths and in both themes.

#### Scenario: Inspect and check a backend

- **WHEN** a user views a backend row and runs its readiness check
- **THEN** the row shows the result and the detail link remains available

#### Scenario: Check a catalog backend without a default

- **WHEN** a backend row or detail receives a check result reporting that no default was checked
- **THEN** the result displays the scope and guidance supplied in the detail
- **AND** a supported model catalog remains usable independently of the check

## ADDED Requirements

### Requirement: Agent model picker explains an unset backend default

The agent form SHALL explain the unset default when the selected backend advertises model discovery and its configured model is null. The form SHALL explain that generation requires a catalog selection or a configured backend default, and SHALL preserve the ability to save an agent with a null model.

#### Scenario: No model is selected and no default exists
- **WHEN** a user chooses a catalog backend with no default and leaves the agent model unset
- **THEN** the model field explains how to choose a model or configure the backend default
- **AND** the catalog's loading, empty, and failure states remain distinct

#### Scenario: Backend supplies an intrinsic model
- **WHEN** a user selects Apple Foundation Models or stub with a null model field
- **THEN** the form does not prompt the user to configure a model on the basis of that null field
