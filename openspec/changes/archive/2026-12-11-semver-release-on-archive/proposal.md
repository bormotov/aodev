# Proposal

## Why

The repository has package versions but no product release version or rule for changing it. Archiving completed OpenSpec changes is a natural release checkpoint; classifying the completed change there will make version bumps consistent and leave a clear trace of why the product version moved.

## What Changes

- Establish one product SemVer version, starting from the existing Python package baseline `0.1.0`; replace the `0.0.0` Rust and WebUI placeholders with that baseline.
- At OpenSpec archive time, inspect the completed change and select the highest applicable bump: breaking public behavior is major, a backward-compatible capability is minor, and fixes, internal work, or documentation-only changes are patch.
- Update the canonical version and all shipped component manifests together, and record the resulting version and bump rationale in the archive result.
- Make archive handling safe to retry: an unchanged already-archived change must not bump the version again.

## Capabilities

### New Capabilities

- `semver-releases`: Product version source of truth, synchronized component versions, and change impact classification at OpenSpec archive time.

### Modified Capabilities

None.

## Impact

The archive workflow in `.agents/skills/openspec-archive-change`, repository release/version metadata, Python package manifests, Rust crate manifests, and `web/package.json`. No HTTP API changes are expected.
