# Tasks

## 1. Core Skill and agent contracts

- [x] 1.1 Add immutable `Skill`, agent skill references, and captured skill values on `AgentConfig`; verify domain tests cover identity, optional project label, and snapshot independence.
- [x] 1.2 Define the asynchronous skill persistence protocol and update agent store contracts for attached skill references; verify protocol tests cover structural conformance and multi-skill references.

## 2. Durable skill and attachment storage

- [x] 2.1 Implement skill create/read/list/update/delete and agent-to-skill attachment behavior in the in-memory store; verify store contract tests cover shared skills, detachment, and deletion of attached skills.
- [x] 2.2 Add SQLite schema version 7 for skills and agent-skill associations, with atomic resolution during session creation; verify tests cover persistence across reopen, association integrity, and verified backup/rollback behavior.
- [x] 2.3 Serialize skill values in session agent snapshots and decode legacy agent/session JSON without skills as empty sets; verify snapshot tests show later skill edits or detachment do not change existing sessions.
- [x] 2.4 Update `AGENTS.md` with the schema version, backup, rollback, and snapshot conventions; verify its migration guidance matches the implementation and versioned backup name.

## 3. Prompt summaries and on-demand body loading

- [x] 3.1 Add the built-in read-only `load_skill` runtime tool and expose only skill IDs, names, and descriptions in initial prompt assembly; verify loop tests show bodies are absent initially and a requested attached body is returned.
- [x] 3.2 Reject load requests for skill IDs absent from the session snapshot and preserve existing backend tool-mode behavior; verify tests cover unknown IDs and backends that reject advertised tools.
- [x] 3.3 Verify prompt tests cover empty skill sets, multiple summaries, captured skill values, and unchanged system prompt, memory, and history ordering.

## 4. Cross-store acceptance

- [x] 4.1 Run focused core and store tests plus the Python lint checks; verify both store implementations satisfy the skill and snapshot contracts and no API or WebUI files changed.
