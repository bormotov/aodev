# Design

## Context

In `aodev_server`, `config.py` resolves paths and independently reads TOML for backends, storage, workspace, and HTTP settings. `cli.py` initializes Loguru before loading those settings, and `config_snapshot.py` reads the selected file again. The backend registry eagerly constructs instances, while the Ollama and llama.cpp parameter validators require model inputs. The development launcher currently forwards one config path.

## Goals / Non-Goals

**Goals**

- Give all configuration consumers one consistent startup view and retain enough source information to explain each effective value.
- Keep the persisted document usable as ordinary input TOML, including on another platform or a later restart.
- Keep existing server composition, tool authorization, offline stub behavior, and HTTP response fields.

**Non-Goals**

- Changes to the Rust skeleton, public configuration endpoints, live configuration changes, and import of legacy data.

## Decisions

1. **Resolve once per invocation.** Bind bootstrap and runtime inputs explicitly in the CLI. Resolve `--data-dir`, `AODEV_DATA_DIR`, or `./data` before opening files, then read the managed file and each explicit file once. Replace the path-driven loader calls with typed views over that result. Drive defaults and environment conversion from the same option definitions, reusing constants and adapter parameter defaults where they already exist. Distinguish omitted arguments from explicit values such as false, empty lists, and values equal to defaults. The usual database path follows the selected data directory as `aodev.db`. Existing storage path overrides keep their precedence. Keep current working-directory semantics for relative options supplied in TOML or through runtime overrides. Independent loader calls would allow the same run to observe different versions of a source.

2. **Retain the file-layer result and the effective result.** Merge nested tables by leaf and treat list-valued options as whole values. Merge `[[backends]]` by opaque id, applying kind-specific defaults before applying parameters for the current kind. Keep presence separate from value and retain source identity at each option. Represent unset optional values internally and omit TOML keys whose unset values have no TOML representation. Keep database path fallback derived from the data directory so serializing defaults does not pin a copy to its original directory. Validate the file-layer result before persisting it and validate the effective configuration before composing services. Resolved secrets, runtime readiness, and invocation controls such as the conformance profile and no-save flag stay outside the persisted settings. A single post-override document could permanently capture temporary overrides or host-specific availability.

3. **Keep configured backends separate from readiness.** Register every built-in backend kind and give each a default entry. Keep the stub selected by default. Represent Ollama and llama.cpp entries with unset model inputs in the configured registry and report the missing input through existing backend readiness and error paths. Skip provider connection, native model loading, and model downloads for those entries. Reuse Apple Foundation Models platform and SDK checks at startup and retain the failure reason for backend checks. Invalid supplied settings remain startup errors. Workspace roots and explicit permission switches retain their existing validation and gating. Making provider construction and workspace authorization unconditional would prevent clean offline startup or change the tool permission model.

4. **Serialize writes for the same managed path.** On regular server startup after configuration validation, render deterministic TOML with the managed header. With saving enabled, reject any explicit input that aliases the destination before mutation. Hold a per-store interprocess lock across managed read and update so two startups cannot overwrite each other's managed changes using stale inputs. Compare proposed bytes to the existing managed file. For a change, stage the candidate in the managed directory, safely capture the prior contents under a distinct ordered backup name, and atomically replace the live file. Leave the old file intact if backup or publication fails. Prune backups beyond ten as part of a successful changed save. Keep failure recovery retryable and avoid rotating on no-op or no-save runs. Use a TOML serializer that round-trips all supported values. Check round-trip coverage of the existing snapshot emitter before reusing it, and justify any writer dependency if one is needed. Direct writes expose partial TOML, and comparison after replacement creates unnecessary backups.

5. **Replay safe configuration diagnostics through the shared logging setup.** Collect ordered read and changed-value records during resolution, configure the shared sink once using the resolved logging settings, then emit the records at INFO under the configured threshold. Use the relevant source name for each record, including the environment variable or CLI flag for an override. Escape multiline values, allow only safe values and variable names, and sanitize credential-bearing URLs. Perform credential resolution outside source merging. Logging entire tables or using provisional sinks complicates redaction and produces duplicate diagnostics.

6. **Project a startup file into the existing inventory fields.** Use the captured contents of the highest-priority file read for the existing singular `config.file` and sanitized `config.contents` fields. Use `defaults` when no file was read and `unavailable` when the captured input cannot be safely represented. Reuse the current sanitization path and preserve startup snapshot semantics even if the managed file is later rewritten. Merged contents and per-option provenance would need a separate API design.

## Risks / Trade-offs

- Persisted explicit overrides become defaults for subsequent runs using that data directory. Document this behavior with an example showing `--config-no-save` for one-off file inputs.
- Source ordering affects partial backend definitions. Validate duplicate ids within a source and test inheritance by id separately from kind changes.
- Concurrent startups may race for a shared managed path, and a crash may leave staging files or interrupt rotation. Use same-directory staging and an interprocess lock, and test failures before publication and restart recovery.
- Existing inventory clients see one contributing file. Preserve the file's identity and contents as captured, even when the effective settings come from several layers.

## Migration Plan

Start with an empty data directory or supply an existing TOML file explicitly through `--config`. Keep the default paths `data/aodev.db` and `logs/aodev.log` for the default working directory layout. Rollback uses the previous binary and its original configuration input. No data conversion is required.
