# Proposal

## Why

In the DevBeam session, two `write` calls sent file contents inside `path` and omitted `text`. The tool reported the missing text and gave the agent no indication that the supplied path also violated filesystem limits. Other filesystem tools can surface invalid names as generic filesystem failures.

## What Changes

- Validate explicit filesystem paths across the agent tools, including each file and directory name, platform-reserved names and characters, filesystem encoding, and length limits applicable to the operation.
- Resolve limits through the implementation language's platform libraries in the destination filesystem context. Keep platform-valid names, including names containing a newline on supported POSIX filesystems.
- Report filename, directory-name and path-length problems through the existing tool error channel. Identify the argument and reason, and report an invalid path first when a supplied path and a content argument are both invalid.
- Apply the same checks to explicit workspace and project directories in change plans, with field diagnostics before submission and validation at the point of application.

## Capabilities

### New Capabilities

### Modified Capabilities

- `workspace-tools` defines common filesystem name and path validation and diagnostics for agent tools that accept paths.
- `workspace-edit` defines validation order and effects for `edit`, `create`, and `write`.
- `workspace-exec` applies directory name and path validation to explicit `cwd`.
- `agent-change-plans` validates proposed directory names and reports directory field errors.

## Impact

The Python server's workspace and change-plan tools share platform-aware validation. CLI and HTTP turns expose the diagnostics through existing tool results and change-plan diagnostics. The HTTP schema and tool parameter schemas continue to represent paths as strings.
