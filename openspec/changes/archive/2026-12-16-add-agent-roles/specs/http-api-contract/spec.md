# Spec Delta

## ADDED Requirements

### Requirement: Explicit managed Skill selections block deletion
Servers advertising agent-roles SHALL return 409 skill_in_use when an agent or role explicitly selects the managed Skill, including archived records. Existing attachment and integration blockers still apply. An explicit exclusion or selection solely by release defaults SHALL NOT block deletion. New explicit managed selections SHALL validate the target atomically with deletion.

#### Scenario: Delete a default-selected Skill
- **WHEN** an agent inherits a managed Skill solely from release defaults
- **THEN** the Skill can be deleted and stops appearing in the next resolved configuration

#### Scenario: Delete a Skill pinned by an archived role
- **WHEN** an archived role explicitly selects a managed Skill
- **THEN** deletion returns 409 until the explicit choice is removed

#### Scenario: Delete races with a new pin
- **WHEN** a managed Skill deletion races with an explicit selection
- **THEN** selection commits and deletion conflicts, or deletion commits and selection returns 404 skill_not_found

### Requirement: Role management is discoverable
Servers advertising `agent-roles` SHALL provide authenticated v1 role list, detail, create, patch, duplicate, reference listing, archive and restore operations plus read-only version defaults. Lists SHALL support cursor pagination. Missing resources SHALL return 404, conflicting names and referenced archives 409, malformed or unknown request fields 400.

#### Scenario: Inspect archive blockers
- **WHEN** archival returns a referenced-role conflict
- **THEN** the operator can page through all blocking IDs with agent names and archive state

#### Scenario: Discover version defaults
- **WHEN** an authenticated client requests defaults for a supported context
- **THEN** it receives the server's applicable choices and release identity without supplying agent settings

### Requirement: Clients can distinguish inheritance from explicit settings
Agent create and patch SHALL accept an optional layered settings object with optional role ID and overrides. Role creation SHALL require only a name. Reads SHALL distinguish defaults, role values, individual choices and resolved configuration. Legacy v1 requests without the extension SHALL preserve existing omission semantics. Conflicting representations SHALL fail atomically.

#### Scenario: Opt into defaults without a role
- **WHEN** a client creates an agent with name, backend and an empty layered settings object
- **THEN** the response contains no assigned role or individual overrides and resolves server defaults

#### Scenario: Preserve legacy omission
- **WHEN** a legacy client omits integration and memory selections during creation
- **THEN** both selections remain empty as specified by the original v1 contract

#### Scenario: Reset one value
- **WHEN** a patch resets one override, explicitly sets another to false and omits a third
- **THEN** only the first inherits, the second is pinned off and the third is unchanged

#### Scenario: Reject mixed writes
- **WHEN** a request combines layered settings and legacy capability selections
- **THEN** the server returns 400 and no partial update is visible
