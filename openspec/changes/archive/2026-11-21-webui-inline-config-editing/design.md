# Design

## Context

`System.tsx` loads info, backends and optional inventory through the generated OpenAPI client. It does not yet request effective configuration. The configuration GET returns startup provenance, pending values and a managed ETag on write-capable servers. PATCH returns changed option identities, sanitized values, override sources and the resulting ETag. The server's configured CORS middleware already allows `If-Match` and exposes `ETag`.

## Goals / Non-Goals

Keep rendering and edit state reusable when configuration moves within System. Keep the startup snapshot and managed revision consistent with server responses and use the existing v1 contract. The proposal defines the feature exclusions.

## Decisions

### Keep configuration state in a reusable section

Add a configuration section to the current System page and load it when `/info` advertises `system-configuration`. Use the existing client and capture both the payload and response ETag. The section owns the snapshot, refresh and mutation lifecycle. The option row receives display data and an edit callback. The dialog owns the active draft and delegates saving to the section. Page Refresh also revalidates configuration. Use a key composed of the full key segments and optional backend ID, which keeps labels and updates distinct across backends. Keep inventory requests and configuration failures independent so the other System sections remain usable.

### Use contract types with small UI metadata

Use the generated GET and PATCH types. The GET option shape currently supplies neither declared type nor a separate default field. Use the PATCH contract's declared scalar type for known writable keys where unambiguous. For options without an unambiguous type, infer from a known default, using a source-`default` value or a small UI metadata entry for a documented default. Keep a row read-only when there is no supported scalar type or safe one-option mapping. Structured and list-capable fields, ambiguous values without a usable default, unknown keys and backend selectors with broader effects remain display-only. Keep optional help in UI strings keyed by option path, independent of backend ID. Display values as text.

Use the safe staged value when present as the ordinary edit starting point, otherwise the running value. Represent unset and a staged removal explicitly. Treat known secret fields and API-redacted scalar values as write-only. For recognized credential-bearing text, check both running and staged representations for masking before prefill. Environment-reference names such as `api_key_env` and `token_env` are ordinary text. Clear secret drafts when the editor closes or on conflict reload. Empty secret input leaves the option untouched unless the user invokes Reset to default. Do not keep submitted secrets in cache or include them in error copy.

### Submit one managed option per request

Encode only the selected option and, for backend entries, its existing ID. Reset sends JSON null, which removes the managed assignment and restores normal source resolution. Validate number input as finite and preserve the integer constraint where the contract specifies it. Send the exact strong tag from the snapshot associated with the draft. Keep at most one write in flight on the section. Reuse the shared button and dialog styles with a labelled form, field-associated validation, keyboard dismissal and focus restoration to the trigger or a surviving section control.

### Reconcile saves with the server's pending projection

On PATCH success, adopt the returned revision and associate its sanitized change records with the affected rows. Close the dialog and reload GET to reconcile pending values and the count. Treat `pending_value` presence as authoritative, including explicit null and equal masked display values. PATCH `restart_required` also accompanies changes that may have no pending effective difference, so the notice counts GET pending rows only. Bind mutation details to their revision and discard them if a later GET has a different revision. After a full reload, infer the override only where the snapshot shows a stored pending value and an explicit file, environment or CLI source. Describe precedence beside the pending value so the notice does not promise an overridden value will take effect.

On `400 validation_error`, show the safe problem title and any available option identifiers by the field and preserve the draft. On `412 config_conflict`, reload GET and show the latest running and staged values in the open dialog. Keep a non-secret draft for review when the option remains editable. Enable a new explicit submission only after the reload succeeds and use the new tag. If the reload fails or the option disappears, show that state and keep Save disabled until there is a valid target and revision. If PATCH succeeds and the follow-up GET fails, distinguish the successful write from the refresh failure and offer refresh without replaying the write.

### Discover read-only policy through the existing API

Require `system-configuration-write` and a usable strong ETag before offering edits. The capability and ETag can both be present with `--config-no-save`. When PATCH returns `403 config_read_only`, disable further edits for the current System view on that connection and present the reason. Initial discovery uses the user's first explicit write attempt. The existing endpoint does not advertise that policy on GET.

## Risks / Trade-offs

- A pending value or override may change between requests → use revision-scoped mutation data, reload after saves, and ignore stale results from older requests or connections.
- UI editor metadata may lag the accepted keys → keep the editable set explicit and exercise supported payloads against the generated contract.
- An editable value may include redacted URL components → treat the field as write-only so editing cannot resubmit the masked representation.
- GET cannot establish that a higher-priority source overrides an equal stored value → only show an override when PATCH reports it for the current revision or GET exposes a stored pending value with higher-priority provenance.

## Migration Plan

Ship with the WebUI. Servers can opt in through existing capabilities. Reverting the WebUI restores the previous System view. Configuration already staged by a user retains its normal server-managed lifecycle.
