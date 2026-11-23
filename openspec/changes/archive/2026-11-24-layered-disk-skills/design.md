# Design

## Context

`aodev-core` models Skills as stored values and `AgentLoop` gives the prompt and `LoadSkillTool` the Skills captured for the turn. Memory and SQLite stores currently resolve managed Skill ID links as part of reading the agent configuration. The server and CLI already pass an optional configured workspace root through composition. This checkout has no first-class project directory or session project selection. Its agent and Skill project labels are reserved metadata.

## Goals / Non-Goals

Keep filesystem access in the Python composition layer and make precedence and attachment filtering testable without disk. The existing HTTP Skill resources and agent/session projections continue to use managed records. Internal callers can supply a project context and select named disk attachments in this change. User-facing controls for those operations belong to the separate API and UI work.

## Decisions

### Supply explicit context at the runtime boundary

Use an internal context provider for known workspaces, their projects, and the active session context. Use opaque workspace and project identities and keep paths in the filesystem adapter. The configured `[workspace].root` supplies the default workspace for regular CLI and server turns without an explicit internal context. Without either source, use global Skills. Keep conformance on its filesystem-free profile.

Projects belong to a workspace and have an optional explicit directory. A project may point to a repository outside the workspace root if it is explicitly supplied as part of that workspace's context. A project without a directory still resolves from its workspace. Read the active context independently of the process working directory, the model's `cd` tool, and legacy project labels. Inferring a project from the current directory would let the execution environment silently change the selected Skill.

### Adopt local OpenCode layouts within each eligible root

Search the selected roots' `.claude/skills`, `.agents/skills`, and `.opencode/skills` sources in that order. Within each source support root-level Markdown and nested `SKILL.md` packages, applying OpenCode's recursion limit and exclusions for hidden entries, `node_modules`, and descendants of a Skill package. Later sources win within the same layer. Use lexical relative-path ordering as a deterministic tie-break within one source. Workspace and project boundaries take precedence over the upstream ancestor walk. Home directories, configured extra sources, and HTTP catalogs are outside the three-layer model. [OpenCode Skill discovery](https://opencode.ai/docs/skills/#discovery)

Parse UTF-8 and YAML frontmatter with a safe loader. Use a valid, trimmed frontmatter `name` for the requested name-based merge, falling back to the Markdown stem or package directory name when absent. Use the description when present and an empty description when omitted, and pass only the Markdown body to the loader. Ignore unrelated OpenCode metadata. OpenCode itself uses a path-derived ID for overrides, while this change follows the requested name semantics so a managed store Skill can be overridden by its name. [OpenCode frontmatter and IDs](https://opencode.ai/docs/skills/#frontmatter)

Run the same trust predicate before scanning either root. Keep its initial trusted value in one constant. Constrain discovery to each canonical root and skip paths that resolve outside it, including escaping links. Read eligible files through the server adapter. Keep invalid, missing, and unreadable files out of the candidate set. For every safely read and parsed candidate, emit exactly one single-line `INFO` record with its full canonical absolute file path, opaque Skill ID, normalized name, scope origin, and source layout directory. Emit this at discovery time, before attachment and precedence resolution, so unattached and shadowed candidates are visible too. Do not log descriptions, bodies, or raw frontmatter. The full path is an explicit exception to the general `INFO` metadata policy; update the repository logging guidance to document this narrow exception.

### Preserve managed links and resolve both kinds of attachment by name

Persist agent workspace bindings and explicit disk-name attachments in both stores. Keep managed Skill ID links and their deletion checks. An existing link supplies the managed record's current name and follows managed renames as before. A disk-name attachment has its own lifetime and stays present when a file disappears. Managed HTTP replacement edits the managed ID list and preserves internal disk-name attachments.

Validate additions against the agent's visibility across known contexts. Resolve for an actual turn using only candidates from its active project and workspace after applying the agent's workspace restriction. Discovery failures leave existing names attached. Deduplicate effective names in attachment order. If legacy managed IDs share a comparison name, the first attached managed record supplies the global fallback for that name. Preserve all stored links and their managed projections. For a name-only attachment whose global fallback is ambiguous, select by stable managed ID order. Merging all visible project Skills directly into the prompt would let a sibling project's instructions affect an unrelated session.

### Keep a single turn-scoped effective set

Use a pure resolver over attached names and candidates with name, description, body, and origin. Compose discovery and resolution in both the CLI and HTTP runner before entering the core loop. Hand the loop one immutable effective set from which it constructs both the prompt catalog and the `load_skill` lookup, preserving the existing `skill_id` argument as an opaque selector from the catalog. Preserve historical Skill body elision and existing tool-mode behavior. Read disk once when preparing each turn and resolve again on the next turn. Resolving independently on each tool call could return a definition different from the one advertised in the prompt.

## Risks / Trade-offs

- Files can disappear or change between turns → Keep durable attachments and allow the next resolution to use a lower layer or omit an unresolved name.
- A malformed local file can collide with a valid global name → Only successfully parsed candidates participate in precedence.
- Trusted disk Skills can contain instructions that influence the model → Limit discovery to the explicitly supplied roots and the agent's visibility. Future directory trust settings can replace the shared predicate.

## Migration Plan

Add the next ordered SQLite migration and use the existing verified pre-upgrade backup. Legacy agents have a null workspace binding and zero disk-name attachments. Preserve their managed links, sessions, and history in both stores. To roll back, stop the service and restore the backup with its matching code. Restoring the backup discards later writes.
