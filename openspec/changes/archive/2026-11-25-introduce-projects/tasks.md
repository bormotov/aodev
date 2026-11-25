# Tasks

## 1. Project records and session storage

 - [x] 1.1 Add the core Project value and internal project store operations to the in-memory and SQLite stores. Verify round trips for projects with and without a directory, distinct IDs for matching names, and persistence across SQLite reopen.
 - [x] 1.2 Add the nullable session project reference to both stores and their internal creation paths. Test that omission remains valid, a known project survives reads and continuation, and invalid project IDs, workspace mismatches, and incompatible agent bindings fail atomically.
 - [x] 1.3 Add the ordered SQLite migration and update the schema and rollback notes in `AGENTS.md`. Extend migration coverage to check that existing sessions have null project references, existing agent references and history survive, and the verified pre-upgrade backup is restorable.

## 2. Project directories and live Skill context

 - [x] 2.1 Validate project registration against the owning workspace using the existing workspace IDs and canonical paths. Verify that directoryless and non-Git projects work and that missing directories, unknown workspaces, and paths that resolve outside the workspace are rejected when supplied.
 - [x] 2.2 Allow a project ID without a project root in `SkillContext`. Resolve the shared per-session context from the stored membership in the CLI graph and server turn runner. Update the wiring tests to cover projectless sessions, sibling projects under one agent, and the fallback when the owning workspace or project root is unavailable.
 - [x] 2.3 Reuse live discovery and attachment resolution for project sessions. Test project, workspace, and global precedence, qualified versus legacy name-based attachments, live file removal and restoration, and containment rechecks when a registered path changes. Update the project context notes in `AGENTS.md`.

## 3. Skill catalog and attachment compatibility

- [x] 3.1 Include stored project roots in the regular server's startup Skill snapshot and qualify entries using their recorded owner and project ID. Verify one scan per canonical root and role, preservation of configured roots, omission of ineligible project directories, and disk-free conformance startup. Update the catalog documentation in `AGENTS.md` and `docs/aodev.example.toml`.
- [x] 3.2 Keep legacy qualified references usable through one durable compatibility alias per matching legacy scope. Verify existing references continue to work in the linked workspace and project, remain inactive in sibling and projectless sessions even when a sibling shares the directory, and preserve the legacy owner across nested workspaces.
- [x] 3.3 Verify through the existing attachment entry point that a workspace-bound agent can select project Skills within its workspace, a global agent can select across workspaces, and attaching a project Skill alone never activates it in another project.

## 4. Integration checks

- [x] 4.1 Run `just py-lint` and `just py-test`. Verify a persisted project session resumes with the same project-local Skill context on both CLI and server turn paths alongside a projectless session with the same agent.
