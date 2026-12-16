# Spec Delta

## ADDED Requirements

### Requirement: Operators manage roles alongside agents
On supporting servers the WebUI SHALL provide Roles beside Agents with creation, inspection, editing, duplication, reference browsing, archive and restore. Archived roles SHALL be hidden by default, available via Show archived, read-only and excluded from assignment. Servers without role support SHALL retain the existing agent forms.

The Roles page SHALL follow the shared catalog list-and-detail pattern. The list pane SHALL contain a role filter and role entries styled like other catalog entries. Create role SHALL open a name form in the detail pane. The role name SHALL NOT replace the list filter. Successful creation SHALL select the new role so another role can be created from the page action. Duplicate and Archive/Restore actions SHALL appear at the bottom of the selected role's detail editor, not beside list entries or the name field.

#### Scenario: Understand blocked archival
- **WHEN** a role is still assigned
- **THEN** the UI explains the block and lists linked agents including archived records

### Requirement: Editors show each inheritance layer
The agent editor SHALL offer no role or one active role and aligned columns for defaults, role name and current value. The role editor SHALL show defaults and current value. Parent columns SHALL be read-only and show resolved values. Only the current column SHALL be editable. Defaults SHALL come from the server. Editors SHALL distinguish configured access from actual runtime guarantees.

Boolean values in every inheritance column SHALL use the shared switch presentation. Parent-layer switches SHALL be disabled; only the final editable layer SHALL accept changes. Column headings SHALL identify system defaults, the selected role and agent values explicitly. The UI SHALL NOT render boolean values as the literal strings `true` and `false`.

#### Scenario: Choose and clear a role
- **WHEN** the operator chooses Developer
- **THEN** the middle header reads Developer and every inherited role setting shows its resolved value
- **WHEN** the operator clears the role
- **THEN** the Role column stays visible with blank cells and unpinned current settings follow defaults

#### Scenario: Read each boolean inheritance layer
- **WHEN** an operator inspects a Boolean setting in the role editor
- **THEN** the system-default value is shown as a disabled switch and the role value as an editable switch
- **WHEN** an operator inspects that setting in the agent editor
- **THEN** system-default and role values are shown as disabled switches and only the agent value is editable
- **AND** no layer is presented as a literal `true` or `false`

#### Scenario: Create multiple roles from the catalog page
- **WHEN** an operator chooses Create role
- **THEN** a name form opens in the detail pane while the role filter remains in the list pane
- **WHEN** the operator saves the new role
- **THEN** the new role is selected and the page action remains available to create another role

#### Scenario: Keep role actions with role details
- **WHEN** an operator selects a role
- **THEN** Duplicate and Archive/Restore appear at the bottom of the detail editor
- **AND** role list entries remain styled like the other catalog lists and contain no actions

#### Scenario: Navigate roles as catalog links
- **WHEN** an operator opens Roles
- **THEN** the role links follow the filter directly and use the shared catalog row, including the same selected state as Projects
- **AND** Show archived follows the list
- **WHEN** the operator follows a role link
- **THEN** the URL identifies the selected role and browser Back restores the previous selection

#### Scenario: Use the shared catalog form
- **WHEN** an operator creates or edits a role
- **THEN** the name field and its actions use the same form layout and button styles as Projects

### Requirement: Explicit choices stay visible
Boolean settings SHALL use horizontal switches. Each edit SHALL pin the resulting value. Explicit values including off SHALL have a distinct outline and accessible override indication. A separate accessible reset button SHALL occupy reserved space beside each explicit current value. Scalar settings SHALL support equivalent pin and reset behavior.

#### Scenario: Return to the inherited value by toggling
- **WHEN** a user toggles twice and saves
- **THEN** the pin and reset remain after reopening, with all switches vertically aligned
- **WHEN** the user resets the item
- **THEN** the pin disappears and the value follows its parent without shifting controls

### Requirement: Operators can apply group actions
Both editors SHALL offer enable all, disable all and reset all for boolean groups and a form-wide reset of overrides. Bulk choices SHALL cover the current group across pages, preserve unrelated settings and leave future items inheriting.

#### Scenario: Clear compared with reset
- **WHEN** an operator disables all integrations and saves
- **THEN** every current integration is pinned off
- **WHEN** the operator resets the integration group
- **THEN** all its items inherit again without affecting Skills or role assignment
