# Proposal

## Why

The WebUI keeps requesting command history pages as long as the server returns a continuation cursor. If a cursor repeats, the browser can keep making requests and flashing the connection indicator without finishing the load.

Safari also reused an expired replay response when opening a fresh session event stream. Each cached response restarted the command history load from its first page.

## What Changes

- Stop loading command history before requesting a cursor already used in the same load.
- Show the existing history load error and retry action while preserving previously loaded history and live command updates.
- Bypass the browser HTTP cache when opening or reconnecting to an event stream.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` gains defined error and retry behavior for a repeated command history cursor and opens SSE connections without using cached responses.

## Impact

The change affects the WebUI command history hook, the shared SSE client, and their tests. It uses the existing HTTP contract and server pagination.
