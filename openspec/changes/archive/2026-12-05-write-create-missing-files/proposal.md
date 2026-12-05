# Proposal

## Why

An agent drafting a new file can end its turn with a tool error by calling `write` before the file exists. Letting `write` create the file with its supplied text makes that call succeed on a fresh path.

## What Changes

- Let `write` create an absent UTF-8 file and any missing parent directories in either mode, including the default `append` mode.
- Keep the current append and overwrite semantics for existing files. Keep `create` available for callers that require the destination to be absent.
- Describe file creation, parent directory creation, and the two modes in the tool definition shown to the model.

## Capabilities

### New Capabilities

### Modified Capabilities

- **`workspace-edit`** covers creation through `write` and the atomic publication of a new target.

## Impact

The Python workspace tools, their tests, and workspace configuration guidance change. The existing `[workspace].write_enabled` setting and tool argument schema cover the new behavior in CLI and regular HTTP turns.
