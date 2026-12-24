## ADDED Requirements

### Requirement: Paginated directories support optional name order

Servers advertising `catalog-name-sort` SHALL accept `sort=name` on every supported operation among `listSkills`, `listDiskSkills`, `listSkillCatalog`, `listAgents`, `listRoles`, `listRoleAgents` and `listProjects`. This explicit option SHALL override the default order after filtering and before pagination. Omission SHALL preserve existing order and cursor behavior. Unsupported sort values SHALL return HTTP 400 with `validation_error`.

#### Scenario: Compatibility
- **WHEN** a client lists managed Skills without sort on a server supporting name order
- **THEN** pages retain ascending opaque ID order even when names sort differently

#### Scenario: Invalid order
- **WHEN** a client requests `sort=unknown` on a supported directory
- **THEN** the response is HTTP 400 with code `validation_error`

### Requirement: Name order spans the eligible directory

For `sort=name` the server SHALL compare Unicode case-folded names in ascending code point order with maximal ASCII digit runs compared by numeric value, then break equal-name ties by ascending opaque ID. Following opaque cursors with unchanged sort, filters, scope and data SHALL return every eligible entry exactly once, regardless of page size.

#### Scenario: Filtering precedes ordering and limiting
- **WHEN** a workspace has Tool 10 and tool 2, another workspace has Alpha, and the client lists the first workspace's projects by name with limit one
- **THEN** the first page contains tool 2 and the second contains Tool 10 with no further cursor

#### Scenario: Ties cross page boundaries
- **WHEN** eligible entries named item 02 and Item 2 have different IDs and the page size is one
- **THEN** the lower ID appears first and the other ID appears exactly once on the next page
