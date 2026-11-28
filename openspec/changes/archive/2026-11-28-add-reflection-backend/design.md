# Design

## Context

The Python runtime resolves backend kinds with a factory registry. `InferenceBackend`, `BackendHealth`, and `BackendModelCatalog` provide the integration points for CLI and HTTP. The client tool loop selects the model once per turn and constructs a text-only prompt projection of stored messages. The public catalog and Agent model binding already accept opaque provider model IDs. See [proposal](proposal.md).

## Goals / Non-Goals

**Goals**

- Fit the hosted provider into the existing inference lifecycle, backend catalog and configuration precedence.
- Make disabled Reflection options inspectable in System and allow its API key to be set through managed configuration with secret-safe readback.
- Exercise the upstream protocol and a complete server turn using deterministic test responses.

**Non-Goals**

- Self-hosted Beam deployments, third-party gateways, Mirror CLI integration and a generic OpenAI-compatible provider.
- New provider-specific controls for reasoning effort, structured output or session affinity.

## Decisions

1. Use an async `httpx` adapter in `aodev-inference` with the fixed HTTPS base `https://api.reflection.ai/openai/v1`, Bearer authentication and redirects disabled. The existing HTTP dependency supports stream lifetime management and injectable test transport. An OpenAI SDK would add a dependency and require custom handling for Reflection's reasoning field and the runtime's error model. [Compatibility](https://developers.reflection.ai/openai-compatibility.md) · [Authentication](https://developers.reflection.ai/authentication.md)
2. Use `POST /chat/completions` with `stream: true` and `stream_options.include_usage: true`. Map `temperature` and `max_tokens` when supplied to `temperature` and `max_completion_tokens`. Map the existing prompt roles to chat messages and the internal memory digest to a system message. Send previous assistant tool calls and tool results with their original IDs. Use `Reflection-Missing-Reasoning-Strategy: auto` when sending assistant history, preserving the shared prompt policy across legacy and cross-provider sessions. Reflection can reconstruct missing reasoning at some cost to answer quality. [Streaming](https://developers.reflection.ai/streaming.md) · [Reasoning](https://developers.reflection.ai/reasoning.md) · [Tool calling](https://developers.reflection.ai/tool-calling.md)
3. Decode SSE records incrementally. Keep tool fragments by index until a valid finish and `[DONE]`, validate the complete batch before yielding any call, and then emit the final chunk after collecting the optional usage record. This prevents calls from a failed stream reaching execution. Ignore unrelated provider metadata such as `obfuscation`. Scope the response to the stream iterator and close the HTTP client using the normal backend lifecycle. [Streaming](https://developers.reflection.ai/streaming.md)
4. Discover `data[].id` with `GET /models` and probe the configured default with `GET /models/{model}` using a URL-encoded path segment. A successful probe must identify the requested model. Reflection's `availability: restricted` can denote account-specific access, so it is not a reason to discard an ID. Use the existing backend catalog registration for disabled Reflection entries so their catalog reports unavailable without contacting the provider. Leave model selection to the existing Agent binding and backend default resolution. [Models](https://developers.reflection.ai/models.md) · [Retrieve a model](https://developers.reflection.ai/api-reference/models/retrieve-a-model.md)
5. Classify known structured codes before applying HTTP status fallbacks. Use `model_not_found` for that provider code and for 404 on model retrieval, `context_length_exceeded` for that code, and `rate_limited` for HTTP 429. Use `unavailable` for connection failure, HTTP 503 and documented upstream-unavailable stream events, `timeout` for HTTP client timeouts, `rejected` for remaining 4xx, and `server_error` for remaining 5xx. Malformed success responses and truncated streams use `bad_response`. Build all public details from fixed local messages and safe status metadata. The current HTTP catalog handler treats unavailable and timeout as 503 and other adapter errors as 502. [Errors](https://developers.reflection.ai/errors.md)
6. Accept `api_key` and `api_key_env` as Reflection credential sources, with the direct value taking precedence. Keep the credential as an ordinary secret option in the managed file, route it through existing atomic managed writes, and classify it as sensitive in config responses and audit logs. Existing API-key masking and the System secret editor must display a blank input for masked values, omit the key from unrelated saves, and send null only when the operator clears it. Reflection options remain in the startup snapshot and option catalog when the backend is disabled, with runtime disablement reported separately. Keep `REFLECTION_API_KEY` setup available in the TOML example. Use 5-second connect and 300-second idle read defaults, matching the remote adapter. Add the direct credential field to the managed PATCH OpenAPI schema and regenerate its DTO and WebUI contract. A fixed endpoint keeps the bearer credential scoped to Reflection's hosted service.

## Risks / Trade-offs

- Reflection rejects malformed tool history. Exercise a streamed tool request and its follow-up, including loading the resulting history in another turn. Keep provider-specific message projection in the adapter.
- A model can disappear between discovery and generation. Use the captured ID for the whole turn and surface the provider error through the existing failure event.
- A successful metadata check verifies model discovery and credentials at the time of the check. Capacity, quota or billing can still cause subsequent generation to fail.

## Migration Plan

Deploy the updated server and generated WebUI types. Configure the Reflection backend and credential in System or provide `REFLECTION_API_KEY` through `api_key_env`, then restart to apply the managed settings. The API key is persisted only in the protected managed file and is masked on readback. To disable the provider, set `enabled = false` and restart. Before rolling back to a release that predates the kind, remove its entries from all active configuration layers and restore the prior backend bindings for affected agents. The change requires no storage migration.
