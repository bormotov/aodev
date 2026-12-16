# Tasks

## 1. Establish the baseline

- [x] 1.1 Read `py/AGENTS.md`, run `just sync` and record the resolved GGUF, llama-cpp-python version and current context policy for comparison.
- [x] 1.2 Run the command below before editing. Record each result, including any decode errors and the managed source path and used flag. Note any failure that does not reproduce. Leave the user's TOML untouched.

```sh
env -u AODEV_TEST_LLAMACPP_N_CTX uv run pytest -v \
  py/packages/inference/tests/integration/test_llamacpp_live.py::test_llamacpp_live_stream \
  py/packages/server/tests/integration/test_llamacpp_workspace_smoke.py::test_gemma4_workspace_tool_round_trip \
  py/packages/server/tests/test_system_config.py::test_sources_snapshot_is_ordered_and_complete
```

## 2. Bound context for live tests

- [x] 2.1 Add the shared pytest fixture from design.md. Verify without loading a model that unset, 8192 and 0 yield 16384, 8192 and 0 respectively, and negative or malformed values report the variable name.
- [x] 2.2 Pass the fixture as n_ctx in both live tests. Run both with the default and verify nonempty streaming through Done and the complete read call, result, reply and stored history. Keep the existing assertions and teardown.
- [x] 2.3 Document the default, positive override and zero in `docs/testing.md`. Run the documented 8192 override example and check the existing backend tests still cover the runtime default. Run `just docs-memory` and `just docs-memory-check` if indexed.

## 3. Isolate the configuration snapshot

- [x] 3.1 Pass `data_dir=tmp_path` to resolve_configuration. Run the snapshot test and verify the managed location equals `tmp_path / "aodev.toml"`, used is false and the existing source checks pass even with a user configuration present.

## 4. Compare results and check regressions

- [x] 4.1 Repeat the exact baseline command on the same model and runtime. Report before and after results per test. Require three passes with no skips. If decoding still fails, capture diagnostics and compare CPU-only execution where feasible. Leave this task open until the default run passes.
- [x] 4.2 After the fix, pass `just py-lint` and three consecutive default `just py-test` runs. Record each outcome and verify both live tests pass every time without skips, weakened assertions or automatic retries. Verify runtime behavior and test selection remain unchanged.

## 5. Investigate and fix intermittent decoding

- [x] 5.1 Reproduce the workspace failure at `n_ctx=16384`. Run each live test alone and the pair in both orders. Compare with the full suite, capture GPU diagnostics and compare CPU-only results on the same GGUF and runtime. Record which conditions reproduce the failure.
- [x] 5.2 Apply a focused test-side fix supported by the diagnostics. Preserve the real model, default GPU settings, teardown and full workspace trace checks. Verify the failing scenario and complete 4.2.

## Baseline evidence

- GGUF: google/gemma-4-12B-it-qat-q4_0-gguf, snapshot 29d097773436b69ff9feafd636ab4cf873786537. llama-cpp-python 0.3.36. Runtime n_ctx=0 selects model metadata (262144).
- Baseline stream and workspace: llama_decode returned -3. Snapshot: /Users/bormotov/Library/Application Support/aodev/aodev.toml, used=True.
- Fixture and backend tests plus isolated snapshot: 50 passed.
- Comparison: all three passed on the same GGUF and runtime in 8.30s, without skips.
- Documentation checks passed; 8192 stream passed when run alone. Full Python run: 2574 passed, 16 skipped, 1 workspace failure (decode -3). A later default comparison had both live tests fail and the snapshot pass.
- Final sequential default comparison: 3 passed, no skips. CPU-only diagnostic: 2 live tests passed in 154.80s. GPU decode failures were intermittent. Python lint passed. Runtime code and test selection were unchanged.
- Subsequent user-reported `just py-test` run at `n_ctx=16384` failed in `test_gemma4_workspace_tool_round_trip` with `llama_decode returned -3` (1 failed, 2574 passed, 16 skipped in 70.87s).
- At 16384, both live tests passed alone and in both orders on GPU and CPU with native diagnostics enabled. The default full suite reproduced the workspace failure (1 failed, 2574 passed, 16 skipped). Instrumented full-suite Metal logs reported an insufficient-memory command-buffer error with n_batch and n_ubatch both 512. The instrumented invocation also lacked the datamodel-codegen executable on PATH, so its unrelated generation test failed.
- A smaller batch of 128 still failed in the default full suite. Running each live test in a fresh pytest subprocess preserved the model, GPU settings, assertions and teardown. No retries were used.
- After isolation, `just py-lint` passed. Three consecutive default `just py-test` runs each reported 2575 passed and 16 skipped in 76.37s, 78.35s and 77.40s respectively. Both live tests passed in every run. Runtime code and test selection remained unchanged.
