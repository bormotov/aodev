# Design

## Context

Configuration validation already rejects a workspace root that is not an existing absolute directory. Several configured paths have different access needs: log and database paths must be writable, the WebUI directory must be readable, and optional Skill catalog roots may be skipped. The process launcher currently refers to earlier prefixed output after a child exits.

## Goals / Non-Goals

**Goals:**
- Make configured path errors actionable at the point they are reported.
- Check write access when workspace edit or write tools are enabled.
- Log unavailable optional Skill catalog roots with the filesystem reason.
- Include recent child output in the launcher's exit summary.
- Keep bearer-token login URLs out of failure summaries.

**Non-Goals:**
- Do not silently drop an invalid workspace setting or start with workspace tools disabled.
- Do not change configuration precedence or path validation.

## Decisions

- Validate read/write access according to each configured path's use. Include the value, failed operation, and repair guidance. A missing workspace directory instructs the operator to create it, update `[workspace].root`, or remove the setting; a relative path or file explains that an existing absolute directory is required.
- When edit/write tools are enabled, check that the workspace root is writable by the service account. File-specific access remains checked when a tool operates on a file.
- Keep optional Skill catalog root discovery non-fatal, but log the root and underlying filesystem error when discovery cannot access it.
- Keep a short per-child output history in the launcher. On unexpected exit, include the latest safe lines in the launcher error and retain prefixed streaming output. Filter URL lines from the summary so login fragments cannot expose bearer tokens.
- Test path validation and the launcher summary independently, including read-only destinations, API startup failure, optional catalog roots, and a child with no diagnostic output.

## Risks / Trade-offs

- Recent child output can contain sensitive data → Include only a small number of recent lines and filter lines containing HTTP(S) URLs.
- Configuration text can be long → The root path is already operator-supplied configuration; include the exact value so the failing path can be found.

## Migration Plan

No data migration is required. Existing invalid configuration remains an error, now with the path and recovery steps.
