# Proposal

## Why

The HTTP API can be exercised end to end but has no usable interactive client. A thin web client will make conversations practical and exercise detached turns, replay, cancellation and recovery against the shared contract.

## What Changes

- Add a responsive browser client for connecting to an API, managing sessions and conversing with streamed output and turn recovery.
- Generate client types from the contract, handle untrusted Markdown safely, and test the UI at unit, component and real-server end-to-end levels.
- Optionally serve a built UI from the Python server with a restrictive CSP; retain independent static hosting and existing API behavior.
- Repair terminal event and durable failure details to meet the existing contract, with black-box conformance coverage.
- Add a self-contained web toolchain, development recipes and contributor documentation.
- Do not change the API contract in this change. Address any discovered gap contract-first in a separate additive change.

## Capabilities

### New Capabilities

- `webui`: Connection, session management, conversation rendering, streaming and recovery in a contract-only web client.

### Modified Capabilities

- `http-api-server`: Optional static UI hosting and its configuration and security boundaries.

## Impact

Adds a Node/pnpm toolchain under `web/`, recipes, ignore rules and documentation, plus Python server configuration and static hosting. Runtime web dependencies include React, TanStack Query, openapi-fetch and a safe Markdown renderer; development dependencies cover Vite, TypeScript, code generation, Biome, Vitest, Testing Library and Playwright. Rust and API behavior remain unchanged.

Prerequisites are the completed `define-http-api-contract-v1` and `add-http-api-server`. Build this slice against the current string message model; `refine-message-model` will retrofit typed parts and persisted reasoning afterwards. Timestamps already exist in the current message schema but are intentionally not displayed. Backend management, message editing, attachments, search, export, offline support and packaging UI assets into Python are out of scope.
