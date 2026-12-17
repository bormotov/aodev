# Design

## Context

See [proposal.md](proposal.md) for motivation. The Python runtime resolves backend kinds through
`BackendRegistry` in `py/packages/server/src/aodev_server/backends.py`. Hosted providers already
share the `HostedChatParams` option parser (`aodev_inference/chat_completions_config.py`), the
message and tool projection (`aodev_inference/chat_completions.py`), the catalog model selection
helpers (`aodev_inference/model_selection.py`), and the streaming/tool assembly state machine
written for OpenRouter (`aodev_inference/openrouter/streaming.py`). The OpenRouter adapter is the
closest behavioral precedent; Reflection is the closest configuration precedent for a fixed
hosted endpoint with a direct or environment-backed key.

The OpenCode inference gateway is OpenAI-compatible: Chat Completions at
`https://opencode.ai/inference/openai/v1/chat/completions`, the model list at
`https://opencode.ai/inference/v1/models`, Bearer `OPENCODE_API_KEY` authentication, and an
optional `x-opencode-session` header that keeps a conversation on one route and reuses its prompt
cache. The Go plan is served from `https://opencode.ai/inference/go` with the same path layout.
Managed option metadata lives in `config_validation.py` and
`devtools/src/aodev_devtools/system_catalog_policy.json`; backend-kind enums appear in
`api/openapi.yaml`, `api/schemas/` and the generated WebUI types.

## Goals / Non-Goals

**Goals:**

- Add the `opencode` kind end to end: adapter, configuration, catalog, readiness, error mapping,
  contract enums, Info capability, WebUI kind picker, system catalog, documentation and tests.
- Reuse the existing hosted chat projection and configuration semantics so the adapter only owns
  gateway-specific behavior.
- Keep the default deployment unchanged: the kind is opt-in and startup performs no network I/O.

**Non-Goals:**

- Native OpenAI Responses, Anthropic Messages or Gemini APIs; multimodal input or output;
  embeddings, transcription or speech models; provider-side tools or routing controls.
- A dedicated WebUI setup page beyond the existing Backends add dialog; the dialog's generic
  credential, model and pending-configuration controls are reused once the kind is offered.
- Retries, fallback to another model or backend, or provider-specific reasoning controls.

## Decisions

1. **Adapter shape and transport.** Add `aodev_inference/opencode/` with an async `httpx` adapter.
   The configured `base_url` is the gateway root (default `https://opencode.ai/inference`); the
   adapter appends `/openai/v1/chat/completions` and `/v1/models`. Use Bearer authentication,
   disabled redirects, 5-second connect and 300-second read defaults, and an injectable transport
   for tests. The existing HTTP dependency already supports stream lifetime control.
   *Alternative:* treat `base_url` as the OpenAI-compatible root and resolve the model list as a
   sibling path - rejected because the gateway documents root plus API path, and the Go plan only
   changes the root.

2. **Options and credentials.** Define `OpenCodeParams` for `base_url`, `model`, and the two
   timeouts, reusing the hosted validation helpers. Keep `api_key` and `api_key_env` with the
   existing precedence (nonblank direct key first), and document `OPENCODE_API_KEY` as the
   conventional environment name. Share the credential resolution currently inside
   `_hosted_chat_factory` instead of copying it. The entry is opt-in, and a configured-disabled
   entry skips provider initialization.
   *Alternative:* extend `HostedChatParams` with `base_url` for every hosted kind - rejected
   because it would change Reflection and OpenRouter option surfaces for no benefit.

3. **Request projection.** Reuse `chat_messages` and `chat_tools`. Send `stream: true`, map
   `temperature` and `max_tokens` to `temperature` and `max_completion_tokens`, and select the
   model with `require_catalog_model(request.model, self._model)`. When
   `CompletionRequest.conversation_id` is present, send it as `x-opencode-session` on every request
   of the turn; the identifier is opaque to the gateway and stays stable across tool round trips.
   Do not send provider routing or OpenRouter-specific fields.

4. **Streaming and tool assembly.** Extract the provider-neutral SSE decoding, usage validation,
   finish-reason handling and indexed tool-fragment assembly from the OpenRouter module into a
   shared `aodev_inference/chat_completions_stream.py` with hooks for reasoning extraction and
   provider error translation. OpenRouter keeps its current behavior, guarded by its existing
   tests; OpenCode supplies its own reasoning fields (`reasoning`, `reasoning_content`) and error
   mapping. A successful stream emits text and reasoning deltas in provider order, then one
   `Done` chunk; complete tool calls are released only after a valid finish and completion marker.
   *Alternative:* copy the state machine into the OpenCode package - rejected because the two
   copies would drift while the wire format is identical.

5. **Catalog and readiness.** Parse the OpenAI list shape (`data[].id`), omit entries the gateway
   marks as non-chat, and return exact IDs sorted and deduplicated. Without a configured default,
   return the existing unset-default status. With a default, call the authenticated model list and
   check exact membership: a rejected credential, transport failure or malformed document is
   reported as a probe failure, distinct from a missing model. Disabled entries are handled by the
   existing server wiring and never contact the gateway.
   *Alternative:* probe per-model metadata - not documented for this gateway.

6. **Error classification.** Map HTTP and in-stream failures to the shared kinds: 400 and other
   4xx to `rejected`, 401/403 to `rejected` with a credential-specific detail, 404 on a completion
   to `model_not_found`, 408 to `timeout`, 413 to `context_length_exceeded`, 429 to `rate_limited`,
   503 to `unavailable`, remaining 5xx to `server_error`, malformed or truncated streams to
   `bad_response`, and transport failures to `timeout`, `bad_response` or `unavailable`. Details
   are fixed local strings; diagnostics carry only HTTP status and error code/type, never provider
   message text, prompt, tool arguments or credentials. Each request makes one attempt, and
   cancellation closes the response.

7. **Configuration and contract wiring.** Add `opencode` to `_BACKEND_FIELDS` and the
   credential-required kinds in `config_validation.py`, register its factory in `backends.py`, and
   add it to the kind enums in `api/openapi.yaml` and `api/schemas/`. Add its option entries to
   `system_catalog_policy.json` and regenerate the system description and WebUI types. Advertise
   an additive `opencode-backend` Info capability on regular servers, following
   `openrouter-backend`, and offer the kind in the Backends add dialog only when it is advertised,
   so an older server never offers a kind it cannot validate. Reuse the dialog's generic
   credential, model and pending-configuration controls.

## Risks / Trade-offs

- The gateway exposes many modalities and model families; the catalog filter could hide a usable
  chat model or keep a non-chat one → verify the live `/v1/models` entry shape during
  implementation and keep filtering limited to explicitly marked non-chat entries.
- Models vary in tool support → keep the catalog useful for text chat and surface the provider's
  rejection when a selected model cannot accept the advertised tools.
- Free-tier models are restricted to OpenCode clients → do not special-case it; report the
  gateway's rejection through the shared error kinds.
- Catalog membership verifies credentials and the default at check time only; capacity, billing or
  a removed model can still fail a later completion.
- Extracting the shared stream decoder touches a working adapter → run the OpenRouter suite after
  the extraction and keep OpenRouter-specific reasoning and error text in its own dialect.

## Migration Plan

Deploy the updated server and generated WebUI types. Add an `opencode` backend entry - through
TOML or the existing System backend editor - with a direct key or `api_key_env`, select its model
for an agent, and restart to apply. To roll back, remove the entries from every active
configuration layer and restore prior agent backend bindings. No database migration is required.

## Open Questions

- Exact `type` values used by `GET /v1/models` for non-chat entries, and whether stream frames
  always echo the provider model identity. Both are verifiable against the live gateway during
  implementation without changing the specs or the task breakdown.
