# Tasks

## 1. Agent API contract

- [x] 1.1 Add the optional `memory_tools` array to Agent create, patch, detail, and list schemas and document the `agent-memory-tools` capability in OpenAPI. Update examples and run `just api-lint`.
- [x] 1.2 Add capability-gated HTTP conformance cases in `test_agents.py` for default, save, read, list, omission, clear, invalid selections, and atomic validation. Verify the cases use HTTP only and pass against the supporting implementation after task 4.1.

## 2. Memory harness and store

- [x] 2.1 Add scope-level resolution to `MemoryService` using trusted session context and reuse atomic `add_if_absent`. Verify all scope levels, projectless defaults, missing bindings, provenance, and concurrent duplicate adds in core and SQLite tests.
- [x] 2.2 Add contextual by-ID update and delete with SQLite visibility predicates checked inside the write transaction. Verify unchanged data for unrelated or unknown IDs, immutable provenance and metadata on update, exclusion of deleted entries from reads, idempotent delete, and unchanged Memory HTTP behavior.

## 3. Agent runtime

- [x] 3.1 Carry the selection through `AgentConfig`, Agent snapshots, and the in-memory and SQLite session stores. Verify older records decode to an empty selection and a reopened session picks up edits to its referenced agent.
- [x] 3.2 Implement the five built-in tool schemas, per-tool guidance, argument checks, contextual queries and mutations, and shared rendering. Test relevant and all-memory search, read-only execution, malformed arguments, identity overrides, and safe outputs containing delimiter-like strings, including duplicate-add responses.
- [x] 3.3 Bind the selected tools after the loop resolves the same context as recall. Wire regular CLI and HTTP runner composition. Test client and native dispatch, event and transcript authorship, replay, a missing project directory, actual user provenance, captured selection, no-tool and stub-only profiles, and successful writes followed by turn failure.
- [x] 3.4 Update `AGENTS.md` to describe explicit memory tool writes and revise the read-only turn guidance. Check that the runtime documentation matches the observable tool behavior.

## 4. Agent management

- [x] 4.1 Regenerate Python models, wire the field and capability to existing Agent handlers, and map reads and lists. Verify atomic rejection, omission, and clearing through server tests and run the HTTP conformance cases from task 1.2.
- [x] 4.2 Regenerate WebUI types with `just web-gen` and add selectable memory tools to the capability-gated agent editor. Verify create, edit, clear, and legacy-server behavior with agent editor tests and run `just web-gen-check`.

## 5. Integration verification

- [x] 5.1 Run the focused core, store, server, and WebUI suites and API lint. Verify an agent configured through management can use memory in a resumed session, and a subsequent turn through the other regular runtime can find the entry in the shared durable store.
