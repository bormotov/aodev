# Design

## Context

`build_graph` wires CLI turns and `TurnRunner._run_turn` wires HTTP turns. Both build a per-turn tool registry and resolve a session project context through `session_skill_context`. The workspace instance already shares directory state across file tools and `cd`. `ExecTool` currently resolves its startup path separately.

## Goals / Non-Goals

- Use one working directory for each turn's workspace tools. Keep the workspace root as the boundary for path resolution and as the base for explicit `exec.cwd` and workspace-relative results.
- Use existing per-turn registry construction, tool events, and inventory. This change requires no new API fields, configuration keys, or persisted directory state.

## Decisions

1. Resolve the session project context before creating the turn's workspace tools in CLI and HTTP. Reuse the canonical project directory already resolved from durable session membership. Seed the workspace instance from that directory only if it is inside the existing configured tool root and passes its directory checks. This reuses project availability rules while keeping roots configured for Skill discovery from granting tool access. Startup inventory can build its registry with the root alone.
2. Store the current directory as workspace-relative components, including when seeding it from the project. Existing workspace walkers continue to resolve subsequent paths from those components. `pwd` formats the absolute path from the same workspace instance, uses normal no-argument validation, and returns the standard text result with the call ID. Existing read and mutation tools already use this instance.
3. Use the current directory for implicit `exec` startup and revalidate it with the existing workspace directory checks before launch. A nonempty explicit `cwd` uses the existing root-anchored resolution and does not update the shared state. The explicit setting gives callers a stable location independent of turn navigation.

## Risks / Trade-offs

- Scripts can do work in a different directory after upgrade when agents omit `cwd`. Use `cwd: "."` for commands that require the workspace root.
- A project directory can disappear or become unusable between turns. Resolve it at turn initialization and fall back to the workspace root. Recheck the selected path before operating on disk so a stale or replaced directory follows existing path-error behavior.
- Each registry owns its own directory components. CLI chat already rebuilds the graph for each input with a workspace, and HTTP creates a fresh registry for each turn execution. Keep directory state out of shared configuration and the process working directory.

## Migration Plan

Deploy with the existing configuration and storage. Calls requiring a specific startup directory can use explicit `exec.cwd`. Rolling back the application restores the previous tool set and defaults.
