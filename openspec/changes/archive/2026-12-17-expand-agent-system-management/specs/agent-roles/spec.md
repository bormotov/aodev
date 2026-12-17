## ADDED Requirements

### Requirement: Show the complete Skill settings catalog
The agent and role editors SHALL show every Skill in the applicable catalog, including disabled Skills and built-in Skills, with its qualified reference and inherited and editable values. An agent without a role SHALL inherit system defaults and retain access to all Skill controls. Explicit exclusions SHALL remain visible until reset.

#### Scenario: Edit an agent without a role
- **WHEN** the catalog contains enabled and disabled Skills and the agent has no role
- **THEN** the editor displays both sets and allows an agent override or reset for each Skill

#### Scenario: Inspect a role exclusion
- **WHEN** a role disables a Skill and the agent inherits the role
- **THEN** the Skill remains visible with the role and agent values off

### Requirement: Respect Skill exclusions for automatic guides
Automatic guide inclusion SHALL respect an effective explicit Skill exclusion from the role or agent layer. Resetting the exclusion SHALL restore normal eligibility for automatic inclusion.

#### Scenario: Exclude a system guide
- **WHEN** an agent explicitly disables a built-in system guide
- **THEN** the guide is not automatically offered for the turn even if system information is available

### Requirement: Independent system permissions
The roles and agents HTTP settings and WebUI SHALL expose exactly two independent system management permissions, read through system information and propose through change plans. Both SHALL follow per-item defaults, role overrides, explicit agent pins and reset. Proposal permission SHALL default to false. Existing effective grants and denials SHALL survive upgrade. Runtime gates and durable ceilings SHALL remain authoritative.

#### Scenario: Override and reset
- **WHEN** a role grants both permissions and an agent explicitly disables proposals
- **THEN** eligible turns offer only inspection until the pin is reset, after which both are eligible

#### Scenario: Propose without reading
- **WHEN** an agent has only proposal permission
- **THEN** an eligible turn can submit a plan using supplied references without inspection tools, current values or privileged diagnostics

#### Scenario: Neither permission
- **WHEN** both permissions are disabled
- **THEN** neither suite is callable even if individual tool selections are enabled
- **AND** no combination grants application or approval authority
