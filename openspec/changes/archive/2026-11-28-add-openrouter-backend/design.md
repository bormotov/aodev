# Design

## Context

The backend registry and managed TOML already support opt-in Reflection entries. The managed PATCH accepts a new named entry and projects pending values into configuration reads. System currently builds its backend configuration groups from returned options and runtime metadata. An OpenRouter entry absent from every startup layer therefore needs a separate entry point in that tab.

## Goals / Non-Goals

- Use the existing backend, agent, turn, and managed configuration contracts for the hosted OpenRouter Chat Completions API.
- Scope the adapter to text chat and aodev client tools. Provider routing controls, provider-side tools, multimodal generation, BYOK and custom endpoints are outside this change.

## Decisions

1. Register `openrouter` in the shared CLI and server composition. Follow Reflection's file and managed credential rules, validation, and timeout defaults (5 seconds to connect, 300 seconds for reads). Document `OPENROUTER_API_KEY` as the conventional name to set in `api_key_env`. Resolve it only for an explicitly configured backend. Use `https://openrouter.ai/api/v1` with Bearer authentication and redirects disabled. Use the existing async HTTP client so the adapter controls stream lifetime, fixture transport and public error mapping. [OpenRouter API overview](https://openrouter.ai/llms.txt)
2. Use `POST /chat/completions` with `stream: true`. Project the same shared text history and memory digest used by other backends, including previous assistant calls and tool results with their original IDs. Map supported turn sampling and token-limit inputs to documented chat parameters. When tools are present, request parameter-aware provider routing so tool definitions are honored. Emit available textual reasoning through the existing reasoning delta type. Leave provider-specific reasoning attachments outside persisted prompt history. [Client tools](https://openrouter.ai/docs/guides/features/tool-calling.md) · [Provider selection](https://learn.openrouter.ai/courses/control-routing/provider-selection)
3. Parse SSE incrementally and skip comments. Treat the final usage frame as accounting even when its content-free choice repeats the finish reason. Wait for a valid terminal reason and `[DONE]` before releasing a validated batch of complete tool calls and the single final chunk. Check HTTP and top-level stream errors before interpreting successful output. Map documented codes and safe status metadata to shared errors. Cover 429, credential rejection, unsupported tool routing, missing models, transport timeouts, truncated streams, and a terminal error after partial output. Close the stream on cancellation or iterator closure. [Streaming and error framing](https://openrouter.ai/docs/api_reference/streaming) · [Tool-calling behavior](https://openrouter.ai/blog/tutorials/tool-calling/)
4. List exact, case-sensitive IDs from `GET /models` for text input and output. For readiness with a configured default, use authenticated `GET /key` to verify credentials and check the ID against the catalog. The two checks distinguish a rejected key from a missing model. Preserve catalog discovery for entries without a default and return the existing unavailable result for disabled entries. [Models endpoint](https://openrouter.ai/docs/api/api-reference/models/get-models) · [Current key endpoint](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key)
5. Advertise support for the kind through an additive `openrouter-backend` Info capability on regular servers, independently of configured backend IDs and managed write availability. Use it to show the setup entry even when all backend lists lack OpenRouter. Keep setup in the existing Backends tab so the saved result appears in the same place. Add the new kind to the managed PATCH schema and regenerate affected types.
6. Submit creation as one PATCH for an unused ID, with `kind: openrouter`, the chosen credential source, and any model. Suggest `openrouter` when available. Check collisions against existing runtime and startup IDs and against pending configuration. On revision conflict reload before allowing a retry and check the ID again. Use the existing pending projection to render the staged group and restart notice across reloads. On restart the group uses the normal option editor with write-only key handling. Prefer an explicit setup entry over injecting a default disabled backend, which would reserve an ID in old configurations and add a runtime resource before the operator opts in.

## Risks / Trade-offs

- Models vary in tool support. Keep the model catalog useful for text chats and surface an error from the provider when a selected model cannot accept the requested tools. Document model selection for tool-enabled agents. [OpenRouter tool-calling behavior](https://openrouter.ai/blog/tutorials/tool-calling/)
- Catalog membership and authenticated key metadata verify readiness at check time. A later completion can still fail due to capacity, account restrictions, or billing.
- A key saved through System resides in the protected managed TOML. The API and logs use the existing masking policy. An environment reference keeps the key outside the file.

## Migration Plan

On the first startup after upgrade, an old or missing TOML exposes OpenRouter setup in System through the new capability. The operator may stage a backend in System and restart, or add an explicit TOML entry and start normally. Before rolling back to a release that predates the kind, remove OpenRouter entries from active configuration layers and restore valid backend bindings for affected agents. No database migration is required.
