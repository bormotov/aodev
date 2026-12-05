# Proposal

## Why

The harness already discovers command templates and runs system actions, but HTTP clients have no way to use them. A structured API lets voice, graphical, and text clients invoke commands consistently across server implementations.

## What Changes

- Add a session command catalog with each effective command's name, description, kind, argument hint, and source.
- Accept a command name and argument string in a dedicated operation. Add versioned text submission that dispatches slash input to that same operation.
- Publish invocations and structured system outcomes through the session event stream. Report progress and completion for compaction, and return displayable search results.
- Start a normal turn from a template's expanded text and record its command provenance in session history. Expose command history for recovery after a missed stream.
- Use the existing problem-document format for rejected requests. Update the shared OpenAPI contract, schemas, examples, conventions, and HTTP conformance coverage.

## Capabilities

### New Capabilities

### Modified Capabilities

- `chat-commands` gains HTTP discovery, invocation, progress, and history.
- `http-api-contract` recognizes versioned, command-aware text submission alongside the existing turn API.

## Impact

The Python server will connect the existing command service to HTTP and extend session event delivery and storage. The shared contract applies to future implementations that advertise the capability. Out of scope are UI work, Skill- or integration-supplied commands, and a separate Skill prefix.
