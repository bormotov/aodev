# Spec Delta

## ADDED Requirements

### Requirement: Skill installation operations are discoverable and authenticated

Supporting implementations SHALL advertise `skill-installation` alongside `skills` in `getInfo`. The API SHALL expose authenticated `GET /v1/skill-install-targets` to list supported targets and `POST /v1/skill-install-previews` to create a preview. Targets SHALL use a system-store discriminator or an opaque workspace ID and SHALL omit host filesystem paths.

#### Scenario: Available targets
- **WHEN** an authorized client lists targets
- **THEN** it sees the system-store target and, when eligible, the active workspace target with a display label

#### Scenario: Unsupported or unauthenticated client
- **WHEN** installation is unsupported or credentials are missing on a server requiring authentication
- **THEN** unavailable install routes are omitted and unauthenticated calls to available routes receive the existing bearer challenge

### Requirement: Skill installation uses explicit preview and decision requests

A strict preview request SHALL contain only the source link and target. A successful preview SHALL return `201`, an opaque preview ID and expiration, and the reviewed manifest and conflict information. `POST /v1/skill-install-previews/{preview_id}/confirm` SHALL require an explicit create or replace action. `DELETE /v1/skill-install-previews/{preview_id}` SHALL cancel an outstanding preview and return `204`.

#### Scenario: Confirm reviewed destination
- **WHEN** the client submits an allowed confirmation for the current preview
- **THEN** the operation returns `200` with the saved managed Skill or disk catalog representation for the bound destination

#### Scenario: Preview and confirmation fail safely
- **WHEN** a request is invalid, the source fetch fails, the preview is unknown or stale, or a conflict prevents the requested action
- **THEN** the API returns a documented problem status and code with no partial installation
- **AND** a preview owned by another viewer is treated as unknown

### Requirement: Skill responses can expose installation provenance

Managed Skill and disk catalog responses SHALL expose optional read-only provenance with the source link and immutable commit when available. Ordinary Skill create and patch SHALL retain strict request validation. Disk paths in installation previews and results SHALL be relative to the applicable workspace or Skill source as documented.

#### Scenario: Existing and imported records coexist
- **WHEN** a client reads Skill lists containing imported and manually created definitions
- **THEN** imported definitions carry their available provenance and manually created definitions without provenance omit it
