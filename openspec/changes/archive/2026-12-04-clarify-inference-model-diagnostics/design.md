# Design

## Context

The audit follows backend configuration, a backend-only readiness check, model discovery, and a completion with its captured turn settings. It uses the current source and test expectations.

| Backend | Source used by generation | Current check and diagnostics |
| --- | --- | --- |
| Ollama | Agent model, then backend `model` | An unset default returns `ok: false` before `/api/tags`. An unset effective model raises `model_not_found`. A configured default is checked against tags, including the existing `:latest` alias. Generation currently classifies any HTTP 404 or detail containing “not found” as a missing model, and can return provider body text. |
| Reflection | Agent model, then backend `model` | An unset default returns early. A configured default is checked using model metadata. Generation without either source raises `model_not_found`. Provider model errors, auth failures and transport failures already have separate paths. A connection failure in readiness currently includes the configured base URL. |
| OpenRouter | Agent model, then backend `model` | An unset default returns early, before verifying the key or catalog. With a default, readiness probes key metadata and exact catalog membership. Generation without either source raises `model_not_found`. Chat 404 has a distinct known tool-routing case and otherwise falls back to a generic “model not found” detail. |
| llama.cpp | Backend `model_path` first, then backend `model` as a Hugging Face ID | Both absent yields “no model_path or model specified” and generation uses `model_not_found`. Readiness resolves the source and may fetch an uncached Hub artifact. The generation load handler can reinterpret an already-classified Hub error based on message text. Hub download, repository lookup and local load failures can expose raw exception text. |
| Apple Foundation Models | Apple SDK system model. Configured `model` is a reporting label. | Readiness reports SDK and platform eligibility, system model availability, or model readiness. An unset label is valid. |
| Stub | Built-in deterministic model | Readiness succeeds and generation works without a configured model. |

Backend resource `model` in the API is generally taken from configured parameters. A null value can also occur for llama.cpp with a configured `model_path` or for an intrinsic model. The agent picker currently always offers “Backend default.” Agent mutations validate explicit model bindings against the configured binding or a supported live catalog. Catalog absence, empty success, and failed validation already have independent paths. The turn loop sends the stored agent choice in its completion request, and the runtime already carries an open-string `error_kind` in both the failed event and persisted Turn. New standalone CLI sessions have no model-selection flag. Continued sessions can carry a stored agent binding.

## Goals / Non-Goals

Use the existing readiness response and turn failure channel to tell the operator which action applies. Keep the health check, agent configuration, and model catalog independently usable. Model fallback, automatic catalog selection, new request fields, and new CLI model-selection syntax are outside the scope.

## Decisions

1. **Readiness keeps its current scope and success criteria.** For enabled Ollama, Reflection, and OpenRouter with no default, keep `ok: false`, no request, and CLI exit 1. Explain the partial result explicitly, for example, “No backend default is configured. This check did not probe the provider. Select a catalog model for the agent, or set this backend's `model` to check the default.” Treating this result as success would claim readiness without a provider probe and change existing automation behavior. Preserve checks of configured defaults, including Ollama's alias match and the existing llama.cpp source resolution and `--load` behavior. Config-disabled or runtime-disabled checks retain their own diagnosis.
2. **Add one generation error kind.** Use `model_required` for an absent effective choice on catalog backends and an absent source on llama.cpp. Use the same kind with backend-specific details. CLI generation tells the user which option to set in the effective config. HTTP/store/SSE retain the existing outer reason, source, and shape. Document the new value in the open-string contract and regenerate affected models and client types. Separate codes for a missing agent choice and a missing llama.cpp option would add error values whose remediation is already described by the backend and message.
3. **Preserve the evidence in resolution failures.** Separate missing configured files or artifacts, unavailable selected models, and unverified route or access failures. Use provider status and model-specific evidence where available. For ambiguous chat 404 replies use wording that accommodates endpoint or routing failure, and preserve the existing OpenRouter tool-endpoint case. Preserve typed failures from llama.cpp source resolution across the load boundary. Keep transport or load failures in existing categories and retain existing missing or unreadable file semantics. Use bounded, single-line details and safe identifiers when appropriate. Keep credentials, credential-bearing URLs, raw provider bodies and native exception text out of user-visible diagnostics. Public checks may refer to the configured default safely and never enumerate the catalog.
4. **Guide the user where they make the choice.** Reuse catalog support and null-default metadata in the agent form and retain its existing catalog error, empty and refresh behavior. Retain null bindings and existing write validation, including for saved agents whose model later disappears. System backend checks already display server detail and can use the revised text without parsing it. Documentation explains the meaning of the inventory field, both catalog selection paths, standalone CLI configuration, and when managed changes take effect.

## Risks / Trade-offs

- An agent can still save with no effective model. Guidance in the picker and a stable run-time code cover both the initial setup flow and existing clients or stored agents.
- A default check can still fail for an agent that has a usable explicit choice. Its detail names the check's target, and discovery stays separately available.
- Provider responses can conflate an unknown model and an inaccessible route. Where metadata does not distinguish them, report the uncertainty and give a relevant verification action.
- Existing consumers might match exact text or treat every model issue as `model_not_found`. Document the additional error value and retain the status, broad reason, and payload structure.

## Migration Plan

Deploy the diagnostics with the API description and WebUI updates. Existing configuration and agent records require no rewrite. A rollback restores the previous diagnostics. Historical failed turns can contain either error kind, so compatibility tests must exercise reads of historical failures and ensure replay or fallback code accepts the stored open-string value across versions.
