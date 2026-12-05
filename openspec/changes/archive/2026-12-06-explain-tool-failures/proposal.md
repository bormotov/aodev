# Proposal

## Why

When a client-mode tool fails, the agent loop records `[tool error] Tool call failed.` as the tool reply even when the tool can explain what happened. The chat displays that reply, and subsequent turns lose the information the model needs to correct its call.

## What Changes

- Put a short, plain-language explanation in the failed tool reply whenever the harness has a safe, specific reason. For example, an `edit` reply can explain that the old text was absent or matched multiple times.
- Use the same diagnostic policy for failures across tools and execution modes. Give unexpected failures a clear internal-error message.
- Preserve existing execution behavior. A client-mode failure still ends the current turn, and its recorded reply is available to the model when a later turn uses that history. A native callback still returns the result to the active model invocation.
- Expose the recorded explanation through the existing HTTP tool return event and session history.

## Capabilities

### New Capabilities

### Modified Capabilities

- `agent-loop` — actionable, safe diagnostics in executor-generated tool replies.
- `http-api-contract` — the diagnostic text is available in the return event and persisted history.

## Impact

Python agent loop and native executor, tool error producers, the OpenAPI event description and example, and HTTP conformance coverage. The WebUI already reads the existing reply text from live events and session messages. The change uses the existing v1 fields and message storage.
