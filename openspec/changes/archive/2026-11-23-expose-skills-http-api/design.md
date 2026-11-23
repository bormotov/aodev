# Design

## Context

See proposal.md for motivation. The core Skill and immutable AgentConfig.skills already exist. Both stores support CRUD, agent attachments, and atomic session capture. Their Skill listing returns a tuple, and Skill names currently have no uniqueness rule. Agent PATCH uses a synchronous callback inside the store transaction. HTTP mappers currently omit skill attachments and captured values. API schemas, examples, generated Python DTOs, and WebUI types must evolve together.

## Goals / Non-Goals

The design provides the same resource behavior for Python and future Rust servers, preserves stored history, and makes conflicts atomic. Scope exclusions are recorded in proposal.md.

## Decisions

### Resource shapes and operations

Use the paths, statuses, operationIds, and field rules in the contract delta. PATCH is JSON merge patch, matching existing Agent operations. Full Skill objects expose the reserved project_label. Agent resources expose skill_ids, which maps directly to the core relationship and avoids embedding potentially large instruction bodies in each agent listing. Session snapshots expose full Skill objects because clients need the captured version independently of live resource changes.

Add skills as a capability for stores implementing the complete operation set and attachment behavior. Protect every Skill route using the existing bearer middleware. Document skill_not_found, skill_name_conflict, and skill_in_use in the shared Problem contract and conventions. Reject null and duplicate skill_ids, preserve omitted IDs, and treat an empty array as replacement with no attachments. Existing Agent archive restrictions apply to attachment edits.

### Atomic store operations

Add managed Skill create and callback-based patch operations with typed name conflicts, mirroring Agent managed operations. Use the existing SQLite immediate transaction and uninterrupted in-memory mutation to validate the resulting name and commit once. Preserve existing low-level callers where compatible. Add bounded cursor pagination through a store method returning Page[Skill], while retaining the tuple-list helper for existing callers. Sort by opaque ID, so edits cannot move records between pages.

Checking names by loading them in the HTTP handler would race across concurrent requests. Perform that check in the store transaction. Compare every stored name using the explicit trim character set in the skills delta. New managed writes store stripped names. Compare case-sensitively and retain internal whitespace. Editing a legacy record without changing its comparison name remains possible even when a legacy duplicate exists. A unique SQL index on raw names would enforce a different rule and fail on existing duplicates, so this design needs no SQLite schema migration.

Add callback-based Skill patching to prevent concurrent disjoint merge patches from overwriting each other. Reuse the existing agent write transaction to validate all supplied skill IDs before any update. Attachment/deletion races must resolve without partial writes or dangling references. Retained links from archived agents keep deletion blocked, consistent with current storage.

### Snapshot mapping and compatibility

Extend Agent create/patch models and the Agent mapper with skill_ids. Extend the session mapper with captured Skill values. Capture by reference through existing create_for_agent, and serialize the stored AgentConfig rather than reading current Skill records during session reads. Legacy snapshots decode to empty skills through the existing codec. Deprecated inline session requests retain their existing input shape.

New response fields are schema-optional for compatibility with implementations lacking skills, and are always emitted where the skills capability applies. Existing clients ignore these additive fields. Regenerate Python DTOs and WebUI API types from the contract. Update examples and documentation with both live references and captured values.

## Risks / Trade-offs

- [Older data contains duplicate or padded names] → Compare normalized names during managed writes and preserve existing IDs, unrelated edits, and session snapshots.
- [Runtime whitespace definitions differ between languages] → Use the explicit character ranges in the spec as the portable comparison rule, including Python's U+001C–U+001F handling.
- [Large bodies enlarge session responses] → Return the persisted capture required by the contract and retain existing request size controls.
- [Concurrent name, patch, attachment, or deletion operations conflict] → Validate and mutate inside one store transaction and test the competing outcomes.

## Migration Plan

Update OpenAPI, schemas, examples, and conventions first. Add HTTP conformance coverage before implementing server routes. Extend store operations and mapping, then regenerate consumers and verify the Python server against the contract. No database schema upgrade is planned. Existing Skill records and session captures remain readable during rollback to the previous code.
