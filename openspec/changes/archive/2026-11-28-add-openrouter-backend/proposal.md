# Proposal

## Why

Operators need to run aodev agents against OpenRouter chat models from the CLI and WebUI. An upgraded installation has no OpenRouter entry, so the WebUI must offer a way to configure the provider on the first startup after upgrade. [OpenRouter API overview](https://openrouter.ai/llms.txt)

## What Changes

- Add the opt-in `openrouter` backend kind with a direct API key or a named environment variable, following Reflection's credential precedence and secret masking.
- Offer OpenRouter setup in System → Backends even when the startup configuration contains no OpenRouter entry. Authorized operators can stage a new backend and its settings in one managed write.
- Stream chat text, reasoning where supplied, usage and client tool calls. Expose the model catalog and a non-generating readiness check through the existing backend operations.
- Keep OpenRouter out of runtime backend selection until an entry has been configured and applied at startup.

## Capabilities

### New Capabilities

### Modified Capabilities

- `backend-config` registers OpenRouter and defines its credential and startup rules.
- `inference-backends` defines OpenRouter streaming, tools, discovery and readiness.
- `webui` makes OpenRouter visible and configurable before any entry exists.

## Impact

The change affects the Python inference and server packages, the managed configuration OpenAPI schema and generated types, the System WebUI, regression coverage and configuration documentation.
