# Design

## Context

See `proposal.md` for motivation. The Python workspace implementation in `py/packages/server/src/aodev_server/workspace.py` centralizes path handling:

- `_components(path)` validates a model-supplied string and splits it into normalized components. It raises `ToolArgumentError` for any path starting with `/`.
- `_walk(root, cwd, path)` and `_open_parent(root, cwd, path)` compose `[cwd, *components]` and open each component from the resolved root with symlink following disabled, rejecting `..` above the root.
- `exec` and `shell` use a separate `_execution_directory` that already accepts an absolute `cwd` inside the workspace root.

The workspace root is stored resolved. Tool results report workspace-relative paths, except `pwd`, which reports the absolute current directory.

## Goals / Non-Goals

**Goals:**

- Accept an absolute path for every path-bearing workspace tool when its normalized location is at or below the workspace root.
- Interpret an accepted absolute path from the workspace root, independent of the turn's current directory.
- Keep all existing containment guarantees: no absolute path outside the root, no traversal above the root, no symlink component, no reads of non-regular files.
- Keep results and error paths workspace-relative so stored transcripts never embed server paths.

**Non-Goals:**

- Expanding `~`, environment variables, or glob patterns.
- Accepting paths through symlinked aliases of the workspace root, or resolving symlinks to prove containment.
- Changing `exec`/`shell` `cwd` behavior, which is already correct.
- Changing HTTP APIs, configuration, capabilities, or storage.

## Decisions

### Normalize absolute paths lexically against the resolved root

For an input whose `Path(...).is_absolute()` is true, apply `os.path.normpath` and compare the result with the stored resolved root using `Path.relative_to`. Reject with a `ToolArgumentError` when the comparison fails.

Lexical normalization is chosen over `Path.resolve(strict=False)` because `create` and `write` target files that may not exist, and resolving would follow symlinks before the no-follow walk, weakening the existing symlink policy. `normpath` also collapses `.` and `..` without touching the filesystem, so an absolute path that normalizes outside the root is rejected before any open.

Alternative considered: call `resolve()` and check `is_relative_to(root)`. Rejected because it would accept paths that reach the root through symlinked aliases and would bypass the deliberate "no symlink component" rule used for tool paths.

### Absolute paths resolve from the root, not the current directory

A normalized absolute path is split into components and passed to the existing walk with no `cwd` prefix. The path therefore means the same filesystem location regardless of `cd` or the turn's starting project.

Alternative considered: strip the root and treat the remainder as a relative path appended to `cwd`. Rejected because an absolute path to a file in the turn's own project would be doubled (`project/project/file`).

### Centralize the choice in path normalization

Change `_components` to accept the root and return both the components and whether resolution starts at the root. `_walk` and `_open_parent` then choose `parts = components` or `parts = [*cwd, *components]`. Every existing read, search, edit, create, and write path flows through these two functions, so one change covers all tools.

The workspace root itself yields an empty component list, which `_relative` already renders as `.` for directory-oriented tools. Mutation tools continue to reject a path that names no file.

### Preserve the no-follow walk after normalization

The normalized components still pass through the existing per-component `os.open(..., O_NOFOLLOW)` walk. Thus an absolute path such as `<root>/link/file` is accepted only if `link` is a real directory; a symlink component is still rejected even though the path started with the absolute root.

### Update tool descriptions rather than only runtime behavior

The `path` schema descriptions currently say "relative to the current working directory". Update `cd`, `ls`, `grep`, `read`, `cat`, and `edit` descriptions, and add equivalent path descriptions to `create` and `write`, so the model knows absolute paths inside the workspace are valid. `pwd` already gives the model an absolute path it can reuse.

## Risks / Trade-offs

- **Symlinked alias of the root is rejected** → An absolute path that reaches the same root through a different symlinked route does not compare lexically. This is intentional: accepting it would require resolving symlinks and would conflict with the no-symlink tool policy. The resolved path reported by `pwd` always works.
- **Absolute paths containing `..` are normalized before the walk** → A component cancelled by `..` is never opened, so a symlink in that cancelled component is not reported. The normalized target is still opened from the root with no-follow semantics, so containment is unchanged.
- **Case-insensitive filesystems** → Lexical comparison is case-sensitive; an absolute path with different casing than the resolved root is rejected. macOS and Linux paths reported by tools use the configured casing, so normal agent reuse is unaffected.
- **Model may pass root for a file operation** → `create`/`write`/`edit` still report "path must name a file"; directory tools treat it as `.`.

## Migration Plan

No data or configuration migration. Deploying the code is sufficient. Rolling back restores the previous code; no persisted state depends on this behavior.
