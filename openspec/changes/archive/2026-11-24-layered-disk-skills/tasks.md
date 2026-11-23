# Tasks

## 1. Context and resolution

- [x] 1.1 Define the internal workspace and project context inputs and effective Skill metadata. Test global-only contexts, projects without a directory, and workspace identity checks.
- [x] 1.2 Implement the pure name resolver and visibility checks for global and workspace-bound agents. Test three-layer precedence, name normalization, deterministic duplicates, sibling and foreign workspace exclusion, and omission of unresolved or unattached names.

## 2. Disk discovery

- [x] 2.1 Implement the server-side OpenCode file reader and shared trust constant. Use temporary directories to test source order, flat and nested layouts, metadata defaults, recursion boundaries, invalid and unreadable files, and escaping symlinks.
- [x] 2.2 Document supported file layouts, session context, and trust behavior in the existing workspace guidance. Verify the documented examples against the discovery fixtures.
- [x] 2.3 Emit one single-line `INFO` log record for every valid disk Skill candidate, including full canonical path, opaque ID, normalized name, scope origin, and source layout. Test one record per candidate and verify that description, body, and raw frontmatter are absent. Update the `INFO` logging guidance in `AGENTS.md` to document this narrow full-path exception.

## 3. Durable attachments

- [x] 3.1 Add workspace binding and named disk attachments to the in-memory and SQLite agent stores. Test reopen, scope and attachment validation, managed link replacement, renames, and managed deletion conflicts, including archived agents.
- [x] 3.2 Add the ordered SQLite migration and rollback notes in `AGENTS.md`. Test a pre-change database to verify managed attachments, sessions, and history survive, new fields default safely, and the backup is readable.

## 4. Turn integration

- [x] 4.1 Wire the resolver into the CLI and HTTP turn runner and use its result for both prompt summaries and `load_skill`. Extend the loop and runner tests to verify winning metadata and body, rejected lookups, history elision, and stable values throughout a turn followed by fresh reads on the next turn.
- [x] 4.2 Verify regular CLI and server composition use the configured workspace default, project context can be supplied internally, and conformance performs no disk Skill discovery. Run the existing managed Skills and agent HTTP conformance tests against the Python server.
