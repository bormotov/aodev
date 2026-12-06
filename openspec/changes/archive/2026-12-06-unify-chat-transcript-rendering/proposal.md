# Proposal

## Why

When WebUI replaces a live turn with persisted messages, prose can split into additional paragraphs and spacing can shift around Thinking and tool activity. Readers should see the same transcript structure throughout a turn whenever the available content is equivalent.

## What Changes

- Apply shared transcript block and spacing rules to streamed drafts, acknowledged responses, and saved history.
- Join adjacent assistant text fragments within the same message or draft step into one Markdown block. Preserve authored paragraph breaks and keep prose, Thinking, tool calls, and results in order at the boundaries supplied by the stream and saved messages.
- Verify at fixed viewport widths that unchanged content retains its block boundaries, paragraph count, indentation, and spacing when a turn settles into saved history.

## Capabilities

### New Capabilities

### Modified Capabilities

- `webui` defines consistent transcript structure and spacing during generation and reconciliation.

## Impact

The WebUI chat reducer, transcript rendering and styling, and browser regression coverage are affected. The plan uses the existing HTTP and SSE payloads and saved message formats.
