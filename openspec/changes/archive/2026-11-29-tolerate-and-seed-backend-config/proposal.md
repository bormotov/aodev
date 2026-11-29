# Proposal

## Why

An older binary refuses to start when a managed or explicit file contains a backend kind or option introduced by a newer release. Meanwhile, kinds that the binary supports can stay invisible in System until an operator creates an entry.

## What Changes

- Accept unknown backend kinds and options in startup files. Log one warning per offending kind or option in each source entry, preserve the data, and keep affected entries unusable. Invalid values of known options and malformed entries still fail validation.
- Protect unknown data during managed writes. Expose only supported options in effective and pending configuration responses, and keep PATCH validation strict.
- During regular serve with saving enabled, append a disabled entry with the kind's defaults for each supported kind missing from the resolved file layers. Keep existing entries and use the current atomic publication, revision and backup rules.
- Skip seeding and publication with `--config-no-save`, in conformance mode and on read-only CLI paths.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `managed-configuration` covers startup preservation and disabled seeding through normal publication.
- `system-configuration` limits effective and pending responses to supported options and protects unsupported file content from PATCH.
- `backend-config` defines when unsupported entries are inert and when supported kinds are seeded.

## Impact

- Python startup resolution, validation, backend loading, configuration projection, managed writes and logging.
- HTTP contract descriptions and black-box conformance coverage for supported option projection, managed writes and seeded entries after restart. Existing request and response shapes suffice.
- The archived `backends-settings-list-detail` change already supplies the list, enable switch and generic Add action. The existing UI can display disabled seeds. Add remains available for extra instances and for kinds that do not yet have an entry on a server without seeding.
- An older binary may reject seeded entries whose kinds it does not support. Before downgrading to such a binary, remove the incompatible entries or restore a compatible managed revision, accounting for later edits.
