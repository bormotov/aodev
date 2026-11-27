# Proposal

## Why

Small models can repeat the same passage indefinitely within one response, especially during reasoning. The harness should stop the loop while generation is still in progress and preserve enough history for the user to decide what to do next.

## What Changes

- Detect exact, consecutive repetitions in streamed answer text and reasoning, including repetitions that span stream chunks.
- Stop the active generation on detection and preserve the partial assistant message with an interruption marker. Publish `model.interrupted` with kind `repetition_detected` and a short sample, and keep the same interruption data in session history after the live event expires.
- Make minimum fragment length and consecutive repeat count tunable through the existing configuration layers. Start with conservative defaults and exercise representative tables, code, and lists before release.
- Leave continuation to the user. Token and time budgets, tool-call repetition, repetition across messages, recovery with different sampling, and UI changes are out of scope. Detection covers incremental generation.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agent-loop` gains streamed repetition detection and an interruption outcome for partial generation.
- `http-api-contract` defines the live interruption event, the durable history marker, and the terminal reason.
- `http-api-server` commits the interrupted message and turn outcome before publishing the interruption.
- `session-storage` preserves interruption metadata and atomically commits the interrupted HTTP turn and partial message.
- `system-configuration` exposes and stages the detection thresholds under the existing source and restart rules.

## Impact

- Shared Python agent loop, inference stream adapters, CLI and HTTP composition, and both session stores.
- Additive v1 OpenAPI and JSON Schema changes, regenerated client types, and deterministic HTTP conformance coverage.
