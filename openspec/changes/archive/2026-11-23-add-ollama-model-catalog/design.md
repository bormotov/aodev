# Design

## Context

`OllamaBackend.check()` already calls `/api/tags` to test its configured default. The adapter still builds every `/api/chat` request from that default. The HTTP server validates Agent writes against startup model bindings, while the store already carries a model in each Agent and session snapshot. System has a backend detail page and a separate readiness action. The Agent form currently builds its model options from the backend record and the existing Agent.

## Goals / Non-Goals

**Goals**

- Share provider access between catalog discovery and readiness while keeping their results independent.
- Preserve the existing model fields and use the effective turn configuration for generation.

**Non-Goals**

- Model installation, deletion, or loading from the catalog UI.
- Catalog adapters for other providers, persistence of catalog results, or changes to the deprecated inline session creation contract.

## Decisions

1. **One protected read for both initial load and refresh.** Add `GET /v1/backends/{backend_id}/models` under the existing backend resource. The optional global capability and per-backend support flag let the WebUI work with older servers and mixed backend types. Use the startup configuration to recognize disabled Ollama IDs and the runtime registry to resolve enabled providers. A dedicated refresh mutation would only invalidate server state if the server cached results. Every read goes directly to the provider, and `no-store` prevents HTTP cache reuse.
2. **Keep provider specifics in the adapter.** Use an optional catalog interface alongside existing backend interfaces. Reuse the configured HTTP transport, authorization, and timeouts with a single tags reader used by discovery and readiness. Take each nonempty `name`, falling back to a nonempty `model` identifier when necessary. Reject malformed shapes as upstream errors, preserve exact names and tags, and deduplicate and sort before exposing IDs. Preserve readiness matching for the default and its `:latest` alias. Keep upstream details and the model list out of the public readiness response. Ollama documents the tags response fields. [Ollama List models](https://docs.ollama.com/api/tags)
3. **Validate a new binding before persistence.** Reuse the same discovery and safe error mapping for Agent writes that need catalog membership. Legacy configured bindings and null continue to work without a provider call. For a patch, validate outside the store transaction, then check the effective backend and model pair again in the existing atomic patch callback before accepting the prefetched result. Reject a stale validation with the specified conflict. Check only the pair required for the change so an unrelated edit can retain a historical binding.
4. **Pass the effective model on the completion request.** Add an optional model to the core request and forward the effective Agent configuration on each loop iteration. Ollama uses that model or its configured default. A turn override to a different backend clears the original binding through the existing selection logic. A request field avoids mutating shared backend instances and allows concurrent turns to select different models. Keep the model returned by Ollama as the reported generation metadata when supplied.
5. **Use one WebUI catalog query for both views.** Scope query state to the connected API, authenticated session, and backend ID, and enable it only when capability and backend metadata agree. Refetch on entry and on the explicit action. In System, show the last successful list as stale after an error. In the Agent form, only current successful results enable new explicit choices, with the saved binding kept visible on edits. The existing backend-default choice remains available and backend switches reset the selected model. Keep the readiness action and its result independent of catalog state.

## Risks / Trade-offs

- The catalog can change between selection, validation, and generation. Validate newly selected models at save time, keep form values when save fails, and report later removals through the existing backend error path.
- A live read adds provider latency to discovery and validation. Use configured timeouts, disable duplicate refresh actions while a request is pending, and keep provider I/O outside store transactions.
- An upstream error may contain sensitive data. Map it to the documented problem without exposing provider credentials, URLs, or raw response bodies.

## Migration Plan

Publish the additive v1 contract and regenerate server DTOs and WebUI types. Existing storage already represents the selected model and requires no schema migration. Deploy the server and WebUI with capability gating. If rolling back after creating Agents or sessions with alternate Ollama bindings, those records remain readable, but old server code generates with the configured Ollama default.
