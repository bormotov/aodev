# Design

## Context

Both tests construct LlamaCppBackend directly in separate Python packages. Its default n_ctx=0 selects the model's context length, 262144 for the inspected Gemma GGUF. The native decode error -3 alone cannot establish memory pressure as the cause. The managed configuration path follows platform defaults independently of cwd.

The workspace round trip failed again with `llama_decode returned -3` at `n_ctx=16384` in the full suite. Both live tests passed in a separate CPU-only run. The cause remains unknown.

## Goals / Non-Goals

Keep the two live scenarios comparable across runs and isolate the missing-file scenario. Leave GPU settings, model resolution, runtime defaults and pytest markers intact.

## Decisions

- Place an opt-in fixture in `py/packages/conftest.py`, the common pytest ancestor. This avoids duplicated defaults and imports between test packages. Read `AODEV_TEST_LLAMACPP_N_CTX` only when requested. Use 16384 when absent, pass positive integers through and preserve zero for metadata-based runs. Reject malformed or negative values before model loading with an error naming the variable.
- Pass the fixture value explicitly to both backend constructors. Keep the existing backend default tests to cover metadata selection.
- Set `data_dir=tmp_path` in the snapshot test and assert the expected temporary managed path and unread status. Changing cwd alone leaves the platform path active. Leave the developer's configuration untouched.

## Risks / Trade-offs

- Compare each live test alone, both execution orders and the full suite with the same GGUF, runtime and context. Capture native GPU diagnostics and compare with CPU-only execution to check whether failures depend on device or test order.
- Require three consecutive successful default `just py-test` runs with both live tests passing each time. Keep all assertions and record failures without automatic retries. CPU-only runs are diagnostic.
- A passing bounded run establishes coverage for these scenarios only. Full-context behavior remains a separate diagnostic question.
