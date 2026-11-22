# Proposal

## Why

Operators need to disable a configured inference backend while retaining its ID and settings so they can enable it again later. System currently shows when a startup prerequisite disables a backend, but it has no persisted setting an operator can edit.

## What Changes

- Add a per-backend `enabled` boolean to layered TOML configuration, defaulting to `true` for existing entries.
- Return the startup value and source for each backend through `GET /v1/system/config`. Stage writes by backend ID through the existing revision-checked PATCH endpoint and apply them at the next startup.
- Keep a configured-disabled backend discoverable and report a safe reason in runtime diagnostics. Run the existing platform and prerequisite checks when the backend is enabled.
- Add a boolean editor to **System → Backends** that uses the existing save, reset, pending and override flows.

## Capabilities

### New Capabilities

### Modified Capabilities

- `backend-config` gains a common backends setting and defines how disabled backend IDs behave during startup and selection.
- `apple-foundation-models` scopes startup eligibility checks to enabled Apple backends and preserves prerequisite diagnostics.
- `system-configuration` exposes the setting, stages per-ID writes and reports disablement independently of configured values.
- `webui` makes the setting editable in the existing Backends tab.

## Impact

The change touches the v1 configuration contract and generated models, Python backend loading and managed configuration, and System configuration editing. Backend resources retain their existing identities and API shapes. Verification covers HTTP conformance, startup and diagnostics, and the WebUI editor.
