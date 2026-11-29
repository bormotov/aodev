# Tasks

## 1. HTTP contract and conformance

- [x] 1.1 Update the GET and PATCH descriptions in `api/openapi.yaml` and applicable shared descriptions for supported option projection and strict writes. Verify the existing schemas, examples and operation IDs with `just api-lint`.
- [x] 1.2 Extend the HTTP-only tests in `api/conformance/tests/test_system_configuration.py` using the existing capability and disposable-server gates. Add a documented, opt-in regular-server fixture with a missing kind and opaque entries. Verify the seed is disabled after restart, opaque rows are absent, unrelated PATCH succeeds, and unsupported PATCH fails without changing the revision. Orchestrate startup and restart outside the HTTP tests. Verify raw preservation in server tests.

## 2. File validation and runtime loading

- [x] 2.1 Separate file classification from strict PATCH validation in `config_validation.py` and apply it to the per-ID merge in `managed_config.py`. Test unknown data from both file sources, inherited kinds, kind changes, opaque TOML values, malformed identity and duplicates, malformed known values and credential diagnostics.
- [x] 2.2 Send supported entries to backend loading, configured backend inventory and model selection. Update regular serve's default-backend inventory path and replay safe, deduplicated warnings after logging setup. Test an inert default ID, explicit selection of another backend, provider factories never called for inert entries, and warnings with the source, ID and offending identifier but no parameter values. Verify logs and inventory snapshots mask unsupported data.

## 3. Managed writes and System responses

- [x] 3.1 Make managed reads and unrelated PATCH candidate validation tolerate stored unknown data. Reject edits targeting inert entries and strictly validate submitted keys by effective kind, including null removals. Test that a valid PATCH preserves opaque entries and values on disk and that rejected and no-op patches preserve the file, revision and backup set.
- [x] 3.2 Project supported options through `system_config.py` for effective, pending and change responses. Test unknown sections and keys, unsupported entries, on-disk changes after startup, pending creation and removal of supported entries, provenance, and secret redaction. Verify the existing HTTP response schemas still validate.

## 4. Writable startup seeding

- [x] 4.1 Derive kind defaults from metadata shared with validation and loading. Add disabled seeds under the existing regular-serve managed lock, before validation and publication. Test coverage of all registered kinds, counts with existing or inert entries, deterministic ID collisions, seed visibility on the first run, and managed provenance after restart without another write or backup.
- [x] 4.2 Test publication failure, backup rotation and no managed writes or seeds under `--config-no-save`, conformance and read-only CLI paths. Test a restart after staging enablement with valid credentials and a restart after removing the only entry of a seedable kind. Verify that startup initializes no provider for a disabled seed.
- [x] 4.3 Update `AGENTS.md` and the managed configuration documentation and example with startup modes, inert entries, seed enablement and downgrade steps. Check that the documented first-run and restart behavior matches the CLI tests.

## 5. End-to-end verification

- [x] 5.1 Run `just api-lint`, the Python configuration, startup, API and backend regression suites, and the gated HTTP tests against both the regular disposable-server fixture and the conformance profile where applicable. Verify the existing WebUI backend list and toggle handle the disabled seeded rows using the unchanged response shapes.
