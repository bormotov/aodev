# Tasks

## 1. Configuration reads and rows

- [x] 1.1 Integrate a configuration section into System using the generated GET operation. Track the snapshot and strong ETag together. Extend System tests for capability gating, page refresh, isolated load failures and continued inventory rendering.
- [x] 1.2 Build the reusable option row and restart notice with shared controls, theme tokens and UI strings. Test source labels and explicit-file details, backend identity, override messaging, pending counts, explicit removal, and equal masked values.

## 2. Single-option editor

- [x] 2.1 Define editable scalar options and optional help keyed by option path. Test API-declared types, the default-value fallback, and display-only behavior for unknown and unsupported fields.
- [x] 2.2 Build the accessible edit dialog with text, number and switch widgets. Test keyboard focus entry and restoration, optional help, integer validation, and blank write-only inputs for secrets and masked credentials.
- [x] 2.3 Submit a typed single-option PATCH with the exact snapshot revision. Test top-level and backend payloads, reset as JSON null, blank-secret handling and duplicate submission prevention.

## 3. Save outcomes and read-only state

- [x] 3.1 Reconcile PATCH success with the latest GET snapshot. Test closure, override and pending updates, no-op saves, and a successful write followed by a failed refresh without a repeated write.
- [x] 3.2 Handle validation beside the field and recover from revision conflicts. Test draft preservation for ordinary inputs, clearing secret drafts, fresh values and revision, explicit resubmission, and reload failure.
- [x] 3.3 Explain unavailable editing when the capability or usable revision is absent or the server returns `403 config_read_only`. Test that values remain visible and subsequent edits are unavailable after that rejection.

## 4. Integration checks

- [x] 4.1 Run `just web-lint`, `just web-test`, `just web-build` and `just web-e2e`. Exercise configuration rows and the dialog in a browser with a write-capable fixture, including keyboard use, narrow layout, and light and dark themes.
