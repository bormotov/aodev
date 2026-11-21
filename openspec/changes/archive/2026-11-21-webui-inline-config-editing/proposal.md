# Proposal

## Why

The managed configuration API can stage edits for restart, but System currently shows only a sanitized startup file and service inventory. Users need to see which values are in use and edit individual managed options from the same page.

## What Changes

- Show effective configuration on the existing System page using a reusable option row with source, masked values, override and pending indicators, and an edit action for eligible options.
- Open one accessible dialog per edit with a text field, number field, or switch, optional help, and a Reset to default action. Use a blank write-only field for secrets.
- Stage single-option changes through the existing revision-checked write API. Show validation failures next to the field, reload values on revision conflict, and refresh the row and restart notice after a save.
- Explain when editing is unavailable, including when a write is rejected because the server started with `--config-no-save`.

### Out of scope

Tabs and page restructuring, list and select widgets, nested forms, backup restore and history, and hot reload.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` adds reusable configuration rows and single-option managed edits on System.

## Impact

Affects the System feature, shared WebUI controls and strings, and WebUI tests. Uses the existing configuration read and write operations and generated client types.
