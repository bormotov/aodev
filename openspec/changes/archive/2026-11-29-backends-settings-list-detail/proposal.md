# Proposal

## Why

The System page's Backends tab shows every backend's full settings stacked on one long page. With four built-in backends plus configured additions — and more expected — finding and changing one backend means scrolling past every other backend's fields. A backend's settings (the Backends tab) and its details (readiness check, model catalog at `#/system/backends/<id>`) also live in two disconnected places.

## What Changes

- The Backends tab becomes a two-level list-and-detail view: a list of backends on the left showing each backend's name and enabled state, and the settings of the selected backend in the remaining space. The list scrolls and offers filtering so it stays usable with many entries.
- The selected backend is deep-linkable at `#/system/backends/<id>`, which now opens the Backends tab with that backend selected. The existing readiness check and model catalog merge into the selected backend's view with their behavior unchanged, so each backend has one place for details and settings.
- The selected backend's fields are grouped into titled sections, with rarely changed fields in a collapsed Advanced section. Option rows, editors, and the pending, override and restart flows are unchanged.
- Adding a backend moves to the list and becomes generic: an unused id, a kind, and the kind's fields, staged in one revision-checked write. This replaces the OpenRouter-only setup dialog while keeping its staging semantics.
- Removing a backend moves to the list: a confirmed removal stages a managed removal of the entry through the existing PATCH flow. Backends supplied by built-in defaults or configuration files cannot disappear this way; the confirmation explains the effect and the enable switch remains the way to disable them.
- The System page's tab structure, its overview's compact backend rows, and all other System sections are unchanged.

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `webui`: The Backends tab becomes a backend list with a per-backend settings detail; the readiness check and model catalog merge into the selected backend's view; fields are grouped with a collapsed Advanced section; generic backend add and confirmed remove actions live on the list.
- `system-configuration`: Pin the managed PATCH semantics this UI relies on: a backend array entry with a new id and a kind creates a managed entry, and removing all of an entry's managed options removes the entry from the managed layer.

## Impact

- `web/`: the System feature (`ConfigurationSection`, `BackendRow`, `BackendDetail`), route and selection handling, interface copy, Vitest and Playwright coverage, web-shots fixtures.
- `api/conformance/`: black-box tests pinning managed backend entry creation and removal over `PATCH /v1/system/config` (no contract change).
- No `api/openapi.yaml` change: the change uses existing managed configuration semantics. What backend settings mean and how they are stored are unchanged.
