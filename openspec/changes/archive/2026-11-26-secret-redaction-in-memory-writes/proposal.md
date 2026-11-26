# Proposal

## Why

Long-lived memory can carry credentials from agent conversations into later sessions, digests, search results, and the UI. The harness needs to remove recognizable secrets before it stores or indexes entry text.

## What Changes

- Scan supplied entry text on every create or text update at the shared harness boundary. Replace matches with typed placeholders before persistence and exact duplicate lookup.
- Notify the write caller of the detected secret kinds, including when a create reuses a duplicate. Keep matched values out of memory write results and diagnostics.
- Ship declarative rules for common API keys and tokens, private key blocks, credentials in URLs and connection strings, and password assignments. Allow the rule data to grow without changing detector code.
- Scope this change to entry text supplied on writes. Guaranteed detection, historical scans, metadata scanning, transcript and general log redaction, and a rule-management UI are out of scope.

## Capabilities

### New Capabilities

### Modified Capabilities

- `memory` gains shared write-time redaction, exact duplicate comparison after redaction, and safe notices in internal, agent-tool, and HTTP write results.

## Impact

- Core memory policy and tool-result rendering, including lifecycle saves through the existing tools.
- The three v2 Memory write operations, their OpenAPI response headers, and HTTP conformance coverage.
- A bundled rule catalog and tests for the core detector, runtime write paths, SQLite persistence and indexing, and diagnostic handling.
