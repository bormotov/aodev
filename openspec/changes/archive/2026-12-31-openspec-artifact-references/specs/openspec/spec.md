# Spec Delta

## ADDED Requirements

### Requirement: Project-scoped OpenSpec references

Servers advertising `openspec-artifact-references` SHALL also advertise `openspec` and expose authenticated GET `/v1/workspaces/{workspace_id}/projects/{project_id}/openspec/resolve` as `resolveProjectOpenSpecReference`. An exact target SHALL identify a current change by name or an archived change by full archive name. The server SHALL return a canonical reference under the same access, opt-in, compatibility, size and filesystem restrictions as existing reads.

#### Scenario: Same name in different places

- **WHEN** a current change and two archive entries share a base name
- **THEN** the current address selects the active directory and each exact archive address selects only its named archive entry
- **AND** an absent exact change returns 404 openspec_change_not_found without searching another namespace

#### Scenario: Scope and safety

- **WHEN** a client requests a disabled project, unsupported CLI or inaccessible resource
- **THEN** the same failure as for existing project OpenSpec reads occurs without disclosing candidates
- **AND** invalid path components and symlink escapes cannot expose files outside the allowed tree

#### Scenario: Read-only operation

- **WHEN** resolution succeeds or fails
- **THEN** it writes no project files, registry, task links, chat messages or OpenSpec events

### Requirement: Explicit archive lookup by former name

The resolver SHALL support an explicit archive lookup by former current name, optionally narrowed by declared creation date. It SHALL match an exact preserved name or one valid archive date prefix followed by that name. A unique match SHALL return the full archive reference with the same artifact selectors. Multiple plausible matches SHALL return a 409 ambiguity problem with candidate names and known creation dates. No match SHALL return 404.

#### Scenario: Reused name

- **WHEN** a new active change uses the old name and two archives match that name
- **THEN** archive lookup ignores the active change and reports both candidates without choosing the latest
- **AND** a creation date distinguishing the two returns the corresponding archive even if its prefix shows a different day

#### Scenario: Incomplete evidence

- **WHEN** multiple candidates remain compatible because dates are missing or equal
- **THEN** the server reports ambiguity without substituting modification time, archive date or document presence for creation evidence

#### Scenario: Already dated name

- **WHEN** an active change already had a date prefix and was archived under its original name
- **THEN** lookup can return that exact archived name without adding or stripping a second prefix

### Requirement: Address individual change artifacts

A reference SHALL select the change itself or one of proposal, design, tasks and specs. An individual delta SHALL use its exact capability name under specs. A section selector SHALL apply only to tasks. Resolution SHALL reject malformed combinations with 400 validation_error and report missing explicit documents with 404 openspec_file_not_found. It SHALL never substitute a different artifact or a current project specification.

#### Scenario: Select a specific delta

- **WHEN** the reference selects the second of several available delta capabilities in an archive
- **THEN** the matching delta opens even when its position in the list changes
- **AND** a missing named delta does not fall back to the first available one

#### Scenario: Invalid selector

- **WHEN** a reference combines design and a section or supplies a capability outside specs
- **THEN** the request fails validation without a document read

### Requirement: Tasks section navigation

Current and archived Tasks documents SHALL expose selectable level-two sections. A section reference SHALL resolve to exactly one matching heading and its one-based source line. Opening it SHALL select Tasks and bring that heading into view after rendering. Missing or ambiguous headings SHALL be reported explicitly. The full checklist SHALL remain readable with original order, nesting and completion state.

#### Scenario: Section after editing

- **WHEN** lines are inserted above a referenced heading without changing its selector
- **THEN** the link reaches the heading at its new position and heading-like text inside a fenced code block is ignored

#### Scenario: Unavailable section

- **WHEN** a section has disappeared or its selector occurs more than once
- **THEN** the user sees an unavailable or ambiguous section notice and can read Tasks without being directed to an arbitrary section

### Requirement: Restore document selection in either OpenSpec view

The project and session OpenSpec views SHALL encode change namespace, name and explicit document selectors in the address. Both SHALL support direct entry, reload, Back, Forward and Copy link for the selected target, including archived documents and sections. Existing active change links SHALL remain valid. The selected item SHALL remain URL state. Copying SHALL use the current address without adding tracking or historical recovery information.

#### Scenario: Project browsing

- **WHEN** the user selects an archived change, switches from Design to a delta and navigates Back
- **THEN** the navigator highlights the same archive entry and Design is restored without opening a conversation
- **AND** Forward or a fresh visit to the delta address restores the exact capability

#### Scenario: Session browsing

- **WHEN** a user opens a section link for the current project in the conversation panel
- **THEN** the session and panel tab are restored with that section, preserving live refresh and the existing panel dismissal behavior
- **AND** navigating or copying never submits a turn or enables actions on archived changes

#### Scenario: Stale address

- **WHEN** an exact target disappears during refresh or before the next visit
- **THEN** the view reports the unavailable target and allows navigation back to its containing document or list without silently switching targets

#### Scenario: Compatibility

- **WHEN** the server supports OpenSpec without the reference capability
- **THEN** existing list, detail, archive and active change links still work and the client sends no resolver requests
