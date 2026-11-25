# Tasks

## 1. Memory contract and policy

- [x] 1.1 Add an optional project ID to the memory record and extend the internal write boundary to derive that label from the originating stored session. Verify with a recording adapter that project writes use the stored ID and projectless writes and old unlabeled records are global.
- [x] 1.2 Add the typed recall scope and shared scope policy over ordered matches. Verify with an adapter holding records from two projects and global memory that filtering and project priority run before the limit, existing order is stable within each group, and projectless queries retain the original order.
- [x] 1.3 Update `StubMemory` and existing test doubles to the new protocol. Run the store and protocol tests to verify the stub's deterministic recall text and discarded writes.

## 2. Turn recall and runtime wiring

- [x] 2.1 Resolve effective recall scope in `AgentLoop` from its runtime setting and the loaded session. Test one recall in each scope with the existing query and limit, including a directoryless project and a projectless session. Verify recall attribution, prompt content, and absence of turn-time writes.
- [x] 2.2 Pass the same typed default through CLI graph construction and server turn-runner composition. Verify through the existing CLI and runner test entry points that project sessions receive the configured scope and projectless sessions still query all memory. Document the setting and scope behavior in `AGENTS.md` and check that the description matches the implementation.
- [x] 2.3 Run the core, store, and server regression suites and the Python HTTP conformance suite. Verify the existing recall event payload and default stub output through the normal runtime paths.
