# Proposal

## Why

Apple Foundation Models offers an on-device inference option on supported Apple Silicon Macs without a separately downloaded model or running inference server. Its stateful sessions and native tool execution require explicit integration with the agent loop rather than a stateless adapter alone.

## What Changes

- Add an optional, lazily imported `apple-fm` backend with availability checks, streaming, bounded session reuse, transcript reconstruction and native tool execution.
- Generalize internal backend capabilities, conversation affinity and loop-owned tool execution; preserve existing client-tool behavior and reject unsupported tools centrally. **BREAKING** for internal backend implementations only.
- Extend backend error kinds and expose optional backend capabilities additively in the HTTP contract; regenerate derived types.
- Add configuration, diagnostics, transcript fixture export, documentation and fake-SDK and opt-in real-device coverage.
- Keep image input, structured generation, cloud inference, reasoning output, parallel generation and non-Apple platforms outside scope.

## Capabilities

### New Capabilities

- `apple-foundation-models`: Apple SDK availability, sessions, streaming, tools and integration behavior.

### Modified Capabilities

- `agent-loop`: capability declarations, conversation affinity, native tool execution and error kinds.
- `inference-backends`: capabilities and shared backend protocol behavior.
- `backend-config`: register and configure the optional Apple backend.
- `http-api-contract`: optional backend capability metadata and additive error kinds.
- `cli`: report Apple backend availability.
- `logging`: safe diagnostics for native backend errors and session reuse.

## Impact

Affects `py/packages/core`, `inference`, `server`, `api`, `web` generated types, `devtools`, docs and AGENTS.md. Adds the platform-marked optional `apple-fm-sdk` dependency: it provides the Python bridge to Apple's framework and is unnecessary for other backends. Existing v1 clients retain their current contract; native step accounting is specified as an extension to the existing per-backend-call limit.
