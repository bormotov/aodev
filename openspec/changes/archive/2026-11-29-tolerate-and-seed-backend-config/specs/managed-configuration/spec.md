# Spec Delta

## MODIFIED Requirements

### Requirement: Regular server startup saves the file-layer result

After resolving and validating startup configuration, regular server startup SHALL save the merged defaults, managed file, and explicit file layers, including preserved unrecognized content and disabled backend seeds. It SHALL exclude environment and CLI overrides, resolved credentials, and runtime component availability. The managed file SHALL use the explicit-file TOML schema and start with a comment warning that the system rewrites it and manual edits may be lost.

#### Scenario: File inputs survive a restart

- **WHEN** an explicit file sets a port and environment or CLI options override it for that run
- **THEN** the server uses the runtime override
- **AND** a subsequent run without the file or runtime overrides uses the persisted file value

#### Scenario: Saving is suppressed

- **WHEN** `--config-no-save` is supplied
- **THEN** the usual sources are read and applied without adding backend seeds
- **AND** no managed file or backup is created, replaced, or rotated

#### Scenario: Conformance and read-only CLI startup

- **WHEN** startup is in conformance mode or uses a read-only CLI path
- **THEN** it adds no backend seeds and leaves the managed file and its backups untouched

#### Scenario: Unsupported data survives normalization

- **WHEN** regular serve saves a merged file layer containing an unsupported backend or unrecognized options
- **THEN** the managed file retains those values under normal source precedence
- **AND** the explicit files remain untouched

#### Scenario: Seeding an existing managed file

- **WHEN** regular serve adds a missing kind to an existing managed file
- **THEN** the seed participates in the same atomic publication, revision and backup rules as other startup changes
- **AND** an identical restart creates no write or backup
