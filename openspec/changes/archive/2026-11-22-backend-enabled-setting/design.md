# Design

## Context

Managed configuration resolves TOML layers by backend ID and captures the effective startup values and sources. PATCH already validates a candidate, compares a strong ETag and publishes the file atomically. Backend readiness and generation dispatch share the runtime backend map. Apple Foundation Models records a disablement reason during its own initialization. System renders API options directly and opens an editor only for paths recognized by its editor table.

## Goals / Non-Goals

**Goals**

- Preserve backend identity across configuration, runtime diagnostics and stored session references.
- Use the same startup setting for API configuration and runtime dispatch.
- Carry the existing per-option revision, reset and override semantics through the WebUI.

**Non-Goals**

- Hot reload or automatic fallback to another backend.
- A new readiness endpoint or a change to the deterministic conformance inference profile.

## Decisions

1. **Treat `enabled` as common configuration metadata.** Extend the canonical PATCH schema with a nullable boolean for managed removal and regenerate its consumers. Validate startup and PATCH values strictly. Resolve omission to a computed `true` for all IDs, with source `default`. Keep omitted values out of saved TOML so legacy files require no rewrite for this field. Preserve the ID-level value and source when a layer changes the provider kind. Strip the setting from provider-specific parameters and classify it as public in the existing configuration projections.

2. **Stage the toggle using the managed store.** Write the boolean for the selected ID and reuse the existing file lock, validation and revision response. If a configured ID exists only in a captured explicit layer and needs a managed entry, supply the known kind needed to represent the ID without copying other provider options. A later explicit `enabled` value continues to take precedence. Include the same computed default in pending comparisons so removing a stored `false` can be represented as a pending reset.

3. **Keep a lightweight disabled backend in the runtime map.** The existing detail, readiness and generation dispatch paths use this map. An unavailable implementation keeps those paths consistent for explicit selections, the default ID and stored sessions. It reports a fixed, safe configuration reason and fails inference with the existing `unavailable` kind, including when a check requests model loading. Validate configuration with the existing rules before dispatching. Invoke provider factories only for configured-enabled entries so a false flag prevents provider setup. Keep Apple's own eligibility path for true, with its reason exposed separately from the configuration boolean.

4. **Register the boolean editor for the API key.** Configuration rows already group by `backend_id` and the save code already constructs a one-option backend PATCH. The API uses `["enabled"]` as the key, so register a boolean editor that recognizes that shape when a backend ID is present. This covers values from explicit and managed sources, which cannot rely on default-only type inference. Reuse the existing dialog, switch, reset and revision handling.

## Risks / Trade-offs

- A later explicit file can override the saved toggle. Surface the winning source and retain the existing override indicator.
- Disabling the default may make an existing session unable to generate. Preserve its backend ID and return an unavailable error with the configuration reason.
- The two disablement causes can look similar in System. Keep the boolean row and the runtime diagnostic visible together.

## Migration Plan

Existing configurations can start with the new binary as-is. A saved toggle takes effect after restart. For rollback to a binary with strict validation that predates the field, restore compatible TOML or remove `enabled` from the managed and explicit files before starting the older binary.
