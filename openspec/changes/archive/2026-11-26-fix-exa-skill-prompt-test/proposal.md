# Proposal

## Why

The Exa integration test expects a sentence that was removed from the current sample Skill, so it fails even though the test already loads the live Skill body. The assertion should verify the behavior that matters: the current saved instructions reach the model request after `load_skill`.

## What Changes

- Replace the stale literal prompt assertion with a check against the current sample Skill content.
- Keep transcript, tool execution, Skill edit, and detach coverage intact.
- Make no production behavior or API changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. This is a test-only correction; `.openspec.yaml` sets `skip_specs: true`.

## Impact

Updates `py/packages/server/tests/test_api.py`. Verification includes the focused Exa/Skill integration test and the full Python test suite.
