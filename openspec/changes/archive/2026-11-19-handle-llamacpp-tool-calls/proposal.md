# Proposal

## Why

The agent loop already dispatches typed tool calls. A recent llama.cpp turn stored Gemma 4 tool-call markers as assistant text and recorded zero calls, so the requested action never reached the workspace registry. The adapter also discards structured deltas whose arguments arrive as JSON strings.

## What Changes

- Normalize complete and fragmented structured llama.cpp tool calls into the existing domain events.
- Recognize Gemma 4 tool-call frames in the model response when the adapter exposes them as content and the active template and request support tools.
- Validate calls before dispatch, preserve call identity in the transcript and return each result to the model for the continuation.

## Capabilities

### New Capabilities

### Modified Capabilities

- `llamacpp-backend` defines accepted tool-call representations, classification of malformed calls and continuation with the result.

## Impact

The llama.cpp adapter, its mapping and tests, and Python HTTP integration coverage are affected. The implementation uses the existing registry, workspace boundaries, and v1 turn events and messages.
