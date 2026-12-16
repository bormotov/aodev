# Proposal

## Why

Two live llama.cpp tests failed during decoding with the model's full context. A separate configuration snapshot test read the developer's managed file and failed its missing-file assertion. Both failures make local Python test results sensitive to the host.

## What Changes

- Record a baseline and compare the same three tests after the fixes.
- Stabilize both live tests in the full Python suite. Require both to pass in three consecutive successful runs of `just py-test` with default settings.
- Give both live tests a shared pytest fixture with a 16384-token default and an optional `AODEV_TEST_LLAMACPP_N_CTX` override. Document the override and preserve model selection.
- Resolve the snapshot test's managed path inside its temporary directory.
- Retain the real model, workspace round trip, snapshot assertions and existing test selection.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The change only controls test inputs.

## Impact

Python inference and server tests, shared pytest setup and `docs/testing.md`. Runtime context defaults, configuration precedence, HTTP contracts and dependencies stay unchanged.
