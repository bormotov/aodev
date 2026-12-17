# Proposal

## Why

Operators need to run aodev agents against models served by the OpenCode inference gateway
(`opencode.ai`). The gateway speaks OpenAI-compatible Chat Completions with Bearer API keys, so it
can serve CLI conversations and existing HTTP sessions without a new client stack or provider SDK.

## What Changes

- Add the opt-in `opencode` inference backend kind for the hosted OpenCode inference gateway, with
  a configurable `base_url` (default `https://opencode.ai/inference`), an optional default model,
  positive connect and read timeouts, and a credential supplied as a direct `api_key` or through
  `api_key_env` (conventional name `OPENCODE_API_KEY`).
- Stream assistant text, available reasoning and token usage, and hand complete client tool calls
  to the existing agent loop.
- Expose the gateway model catalog and a non-generating readiness check through the existing
  backend operations; agents can select an exact model ID for a turn.
- Forward the turn's conversation identifier as the gateway session header so routing and prompt
  cache reuse stay stable across a turn's requests, including follow-ups after tool results.
- Register the kind in server and CLI composition, managed configuration validation, and the
  managed PATCH backend-kind schema; document setup in the example TOML and system catalog.
- Advertise an additive `opencode-backend` Info capability and offer the `opencode` kind in the
  existing Backends add dialog only when the server advertises it, reusing the generic credential,
  model and pending-configuration controls.

## Capabilities

### New Capabilities

### Modified Capabilities

- `backend-config`: registers the `opencode` kind, its option set and its credential rules.
- `inference-backends`: defines OpenCode streaming, client tool calls, model discovery, readiness
  and failure handling.
- `webui`: offers the `opencode` kind in the Backends add dialog behind the new Info capability.

## Impact

The Python inference and server packages, the managed configuration OpenAPI kind enums and their
generated JSON schemas and WebUI types, the system catalog policy and generated system description,
the WebUI Backends add dialog, the example TOML documentation, and unit, server, WebUI and HTTP
conformance coverage. No storage migration is required.
