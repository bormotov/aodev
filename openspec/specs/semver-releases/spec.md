# semver-releases Specification

## Purpose

Defines one SemVer release version for the product and makes each completed OpenSpec change advance that version according to its impact. This keeps component metadata aligned and makes archive-time release decisions repeatable.

## Requirements

### Requirement: Product components share one SemVer version

The repository SHALL maintain one canonical product version in SemVer `MAJOR.MINOR.PATCH` form, and every shipped component manifest SHALL use that same version. The initial canonical version SHALL be `0.1.0`.

#### Scenario: Read the product version
- **WHEN** a release consumer reads the canonical version
- **THEN** it receives a valid `MAJOR.MINOR.PATCH` SemVer value used by all shipped component manifests

#### Scenario: Initialize the shared baseline
- **WHEN** shared product versioning is introduced
- **THEN** the canonical version and shipped component manifests report `0.1.0`

### Requirement: Archive classification selects a SemVer increment

The OpenSpec archive workflow SHALL inspect the completed change's proposal, delta specifications, and implementation summary to classify its highest user-visible impact. A backward-incompatible public behavior change SHALL select a major increment, a backward-compatible capability SHALL select a minor increment, and fixes, internal work, or documentation-only changes SHALL select a patch increment. When evidence is ambiguous, the workflow SHALL resolve the classification before archiving.

#### Scenario: Archive a breaking change
- **WHEN** a completed change includes a backward-incompatible public behavior change
- **THEN** the workflow selects a major increment even if it also contains lower-impact changes

#### Scenario: Archive a compatible capability
- **WHEN** a completed change adds a backward-compatible public capability and no breaking change
- **THEN** the workflow selects a minor increment

#### Scenario: Archive a fix or internal change
- **WHEN** a completed change contains no breaking change or new public capability
- **THEN** the workflow selects a patch increment

### Requirement: Successful archive advances all version metadata together

When a change is successfully archived, the workflow SHALL increment the canonical product version by the selected SemVer level, update every shipped component manifest to that exact version, and report the previous version, resulting version, increment level, and rationale. It SHALL NOT leave a successful archive with only some version metadata updated.

#### Scenario: Successful patch archive
- **WHEN** version `0.1.0` is archived as a patch change
- **THEN** the canonical version and every shipped component manifest become `0.1.1` and the archive result reports the patch rationale

#### Scenario: Failed archive
- **WHEN** archive validation or the archive operation fails
- **THEN** the canonical version and component manifests remain unchanged

### Requirement: Repeating an archive does not repeat its version increment

The archive workflow SHALL associate the version increment with the archived change so that retrying or reviewing an already archived change does not increment the product version again.

#### Scenario: Retry an already completed archive
- **WHEN** the archive workflow is invoked again for a change whose archive and version update already completed
- **THEN** it reports the existing archive outcome and leaves the product version unchanged
